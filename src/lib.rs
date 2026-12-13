#![forbid(unsafe_code)]
//! Decode complete little-endian GGML blocks into caller-owned f32 storage.
use half::f16;
use std::fmt;

mod q4_0;
mod q4_1;
mod q5_0;
mod q5_1;
mod q8_0;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Format {
    Q4_0,
    Q4_1,
    Q5_0,
    Q5_1,
    Q8_0,
}

impl Format {
    pub fn block_bytes(self) -> usize {
        match self {
            Self::Q4_0 => 18,
            Self::Q4_1 => 20,
            Self::Q5_0 => 22,
            Self::Q5_1 => 24,
            Self::Q8_0 => 34,
        }
    }
    pub fn from_ggml_id(id: u32) -> Option<Self> {
        match id {
            2 => Some(Self::Q4_0),
            3 => Some(Self::Q4_1),
            6 => Some(Self::Q5_0),
            7 => Some(Self::Q5_1),
            8 => Some(Self::Q8_0),
            _ => None,
        }
    }
}

#[derive(Debug, Copy, Clone, Eq, PartialEq)]
pub enum DecodeError {
    PartialBlock,
    OutputLength,
    NonFiniteMetadata,
    TooManyBlocks,
}
impl fmt::Display for DecodeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{self:?}")
    }
}
impl std::error::Error for DecodeError {}

const QK5_0: usize = 32;
struct BlockQ4_0 {
    d: f16,
    qs: [u8; 16],
}
struct BlockQ4_1 {
    d: f16,
    m: f16,
    qs: [u8; 16],
}
struct BlockQ5_0 {
    d: f16,
    qh: [u8; 4],
    qs: [u8; 16],
}
struct BlockQ5_1 {
    d: f16,
    m: f16,
    qh: [u8; 4],
    qs: [u8; 16],
}
struct BlockQ8_0 {
    d: f16,
    qs: [i8; 32],
}
impl BlockQ4_0 {
    const BLCK_SIZE: usize = 32;
}
impl BlockQ4_1 {
    const BLCK_SIZE: usize = 32;
}
impl BlockQ5_1 {
    const BLCK_SIZE: usize = 32;
}
impl BlockQ8_0 {
    const BLCK_SIZE: usize = 32;
}
fn field<const N: usize>(b: &[u8], at: usize) -> [u8; N] {
    b[at..at + N].try_into().unwrap()
}
fn half_at(b: &[u8], at: usize) -> f16 {
    f16::from_bits(u16::from_le_bytes(field(b, at)))
}

/// Decode 32 output values per complete block. Errors leave the output untouched.
pub fn decode(format: Format, bytes: &[u8], out: &mut [f32]) -> Result<(), DecodeError> {
    let width = format.block_bytes();
    if bytes.len() % width != 0 {
        return Err(DecodeError::PartialBlock);
    }
    let blocks = bytes.len() / width;
    if blocks > 1 << 26 {
        return Err(DecodeError::TooManyBlocks);
    }
    if blocks.checked_mul(32) != Some(out.len()) {
        return Err(DecodeError::OutputLength);
    }
    let bias = matches!(format, Format::Q4_1 | Format::Q5_1);
    for b in bytes.chunks_exact(width) {
        if !half_at(b, 0).is_finite() || (bias && !half_at(b, 2).is_finite()) {
            return Err(DecodeError::NonFiniteMetadata);
        }
    }
    for (b, y) in bytes.chunks_exact(width).zip(out.chunks_exact_mut(32)) {
        let d = half_at(b, 0);
        match format {
            Format::Q4_0 => BlockQ4_0::to_float(&[BlockQ4_0 { d, qs: field(b, 2) }], y),
            Format::Q4_1 => BlockQ4_1::to_float(
                &[BlockQ4_1 {
                    d,
                    m: half_at(b, 2),
                    qs: field(b, 4),
                }],
                y,
            ),
            Format::Q5_0 => BlockQ5_0::to_float(
                &[BlockQ5_0 {
                    d,
                    qh: field(b, 2),
                    qs: field(b, 6),
                }],
                y,
            ),
            Format::Q5_1 => BlockQ5_1::to_float(
                &[BlockQ5_1 {
                    d,
                    m: half_at(b, 2),
                    qh: field(b, 4),
                    qs: field(b, 8),
                }],
                y,
            ),
            Format::Q8_0 => BlockQ8_0::to_float(
                &[BlockQ8_0 {
                    d,
                    qs: field::<32>(b, 2).map(|x| x as i8),
                }],
                y,
            ),
        }
    }
    Ok(())
}
