//! Made-up MeshCore packets. No real node, name or place.

#![allow(dead_code)] // each test file uses some of these
#![allow(clippy::unwrap_used, clippy::indexing_slicing, clippy::arithmetic_side_effects)]

use ed25519_dalek::{Signer, SigningKey};

pub fn key() -> SigningKey {
    SigningKey::from_bytes(&std::array::from_fn(|i| i as u8))
}

pub fn packet_by(number: u8, payload: &[u8], route: u8, path: &[u8], tag_size: u8) -> Vec<u8> {
    let mut raw = vec![(number << 2) | route];
    if route == 0 || route == 3 {
        raw.extend([1, 2, 3, 4]);
    }
    raw.push(((tag_size - 1) << 6) | (path.len() as u8 / tag_size));
    raw.extend(path);
    raw.extend(payload);
    raw
}

pub fn packet(number: u8, payload: &[u8]) -> Vec<u8> {
    packet_by(number, payload, 1, &[], 1)
}

pub fn advert_payload(details: &[u8]) -> Vec<u8> {
    let mut signed = key().verifying_key().to_bytes().to_vec();
    signed.extend(1_800_000_000_u32.to_le_bytes());
    let mut payload = signed.clone();
    // MeshCore signs and reads at most 32 bytes of details.
    signed.extend(&details[..details.len().min(32)]);
    payload.extend(key().sign(&signed).to_bytes());
    payload.extend(details);
    payload
}

pub fn public_key() -> [u8; 32] {
    key().verifying_key().to_bytes()
}

pub fn advert(details: &[u8], path: &[u8]) -> Vec<u8> {
    packet_by(4, &advert_payload(details), 1, path, 1)
}
