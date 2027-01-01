//! Records what your listening node hears. The Bluetooth connection itself is behind [`node::Connect`], so that tests can
//! use a pretend node.

pub mod node;
pub mod record;
