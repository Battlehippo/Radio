//! Records what the listening node hears about your nodes, until stopped.

use crate::node::{Connect, LinkLost, Node};
use checkup_core::meshcore::keep::{Keeper, hex};
use checkup_core::recording::{Edge, End, FORMAT, Line, Start};
use std::fs::{DirBuilder, File, OpenOptions};
use std::path::{Path, PathBuf};
use std::{fmt, future::Future, io, io::Write, pin::pin, time::Duration};
use tokio::{select, time::sleep};

const RETRY_AFTER: Duration = Duration::from_secs(5);

#[derive(Debug)]
pub enum Failed {
    /// The node could not be reached at the start. Losing it later is a gap in the recording, not a failure.
    Link(LinkLost),
    File(io::Error),
}

impl fmt::Display for Failed {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        match self {
            Failed::Link(why) => why.fmt(f),
            Failed::File(why) => write!(f, "the recording could not be saved: {why}"),
        }
    }
}

impl std::error::Error for Failed {}

/// Saves one JSON line for each fact, in a new file in `folder`, and returns the file. `say` gets each line too.
pub async fn record<C: Connect>(
    connect: &C,
    mine: &[[u8; 32]],
    folder: &Path,
    stop: impl Future<Output = ()>,
    clock: impl Fn() -> i64,
    mut say: impl FnMut(&Line),
) -> Result<PathBuf, Failed> {
    let (node, info) = Node::open(connect).await.map_err(Failed::Link)?;
    let mut node = Some(node);
    let first = received(&mut node).await;

    let mut mine = [mine, &[info.key]].concat();
    let t = clock();
    let (path, mut file) = new_file(folder, t).map_err(Failed::File)?;
    let mut save = |line: Line| {
        file.write_all(format!("{}\n", serde_json::to_string(&line)?).as_bytes())?;
        say(&line);
        Ok(())
    };
    let mut keeper = Keeper::new(mine.clone());
    mine.sort_unstable();
    mine.dedup();
    let mine = mine.iter().map(|key| hex(key)).collect();
    save(Line::Start(Start { t, format: FORMAT, listener: hex(&info.key), radio: info.radio, mine })).map_err(Failed::File)?;

    let mut stop = pin!(stop);
    let mut taken: u32 = 0;
    while let Some(link) = &mut node {
        let heard = select! {
            biased;
            () = &mut stop => break,
            heard = link.packet() => heard,
        };
        if let Ok(raw) = heard {
            taken = taken.saturating_add(1);
            if let Some(kept) = keeper.take(&raw, clock()) {
                save(Line::Heard(kept)).map_err(Failed::File)?;
            }
            continue;
        }
        node = None; // lets go of what is left of the connection before making a new one
        save(Line::Gap { t: clock(), gap: Edge::Start }).map_err(Failed::File)?;
        select! {
            biased;
            () = &mut stop => break,
            again = reconnect(connect) => node = Some(again),
        }
        save(Line::Gap { t: clock(), gap: Edge::End }).map_err(Failed::File)?;
    }

    let last = received(&mut node).await;
    let not_passed_on = first.zip(last).and_then(|((before, waiting_before), (after, waiting_after))| {
        // Those waiting at the first count are in it, but were taken later.
        let counted = i64::from(after).checked_sub(before.into())?.checked_add(waiting_before)?;
        let missed = counted.checked_sub(taken.into())?.checked_sub(waiting_after)?;
        (missed >= 0).then_some(missed) // less than nothing: the node restarted
    });
    let Keeper { others, bad_signatures, unreadable, .. } = keeper;
    save(Line::End(End { t: clock(), end: true, others, bad_signatures, unreadable, not_passed_on })).map_err(Failed::File)?;
    Ok(path)
}

/// The node's own count, and how many packets in it are still waiting to be taken.
async fn received<L: crate::node::Link>(node: &mut Option<Node<L>>) -> Option<(u32, i64)> {
    let node = node.as_mut()?;
    let count = node.received().await?;
    Some((count, i64::try_from(node.waiting()).ok()?))
}

async fn reconnect<C: Connect>(connect: &C) -> Node<C::Link> {
    loop {
        // Out of range, switched off, Bluetooth off: any of these may pass.
        if let Ok((node, _)) = Node::open(connect).await {
            return node;
        }
        sleep(RETRY_AFTER).await;
    }
}

/// A new file that only this account can read; never an existing one.
fn new_file(folder: &Path, t: i64) -> io::Result<(PathBuf, File)> {
    let (mut make_folder, mut make_file) = (DirBuilder::new(), OpenOptions::new());
    make_folder.recursive(true);
    make_file.write(true).create_new(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt};
        make_folder.mode(0o700);
        make_file.mode(0o600);
    }
    make_folder.create(folder)?;
    let path = folder.join(format!("{t}.jsonl"));
    let file = make_file.open(&path)?;
    Ok((path, file))
}
