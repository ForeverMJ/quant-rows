use quant_rows::{decode, DecodeError, Format::*};
#[test]
fn errors_preserve_output() {
    for fmt in [Q4_0, Q4_1, Q5_0, Q5_1, Q8_0] {
        let width = fmt.block_bytes();
        let mut raw = vec![0; 2 * width];
        let mut dst = [123.; 64];
        assert_eq!(
            decode(fmt, &raw[..width + 1], &mut dst),
            Err(DecodeError::PartialBlock)
        );
        assert_eq!(
            decode(fmt, &raw[..width], &mut dst),
            Err(DecodeError::OutputLength)
        );
        raw[width..width + 2].copy_from_slice(&0x7c00u16.to_le_bytes());
        assert_eq!(
            decode(fmt, &raw, &mut dst),
            Err(DecodeError::NonFiniteMetadata)
        );
        assert_eq!(dst, [123.; 64]);
        assert!(decode(fmt, &[], &mut []).is_ok());
    }
}
#[test]
fn wire_layout_all_formats() {
    for (fmt, expected) in [
        (Q4_0, (-7., 2.)),
        (Q4_1, (3., 12.)),
        (Q5_0, (1., -6.)),
        (Q5_1, (19., 12.)),
        (Q8_0, (-95., -95.)),
    ] {
        let mut b = vec![0xa1; fmt.block_bytes()];
        b[..2].copy_from_slice(&0x3c00u16.to_le_bytes());
        if matches!(fmt, Q4_1 | Q5_1) {
            b[2..4].copy_from_slice(&0x4000u16.to_le_bytes());
        }
        if matches!(fmt, Q5_0 | Q5_1) {
            let at = if fmt == Q5_0 { 2 } else { 4 };
            b[at..at + 4].copy_from_slice(&0xffffu32.to_le_bytes());
        }
        let mut y = [0.; 32];
        decode(fmt, &b, &mut y).unwrap();
        assert_eq!(y[..16], [expected.0; 16]);
        assert_eq!(y[16..], [expected.1; 16]);
    }
}

#[test]
fn nonfinite_bias_in_last_block_is_atomic() {
    for fmt in [Q4_1, Q5_1] {
        let width = fmt.block_bytes();
        let mut raw = vec![0; 2 * width];
        raw[width + 2..width + 4].copy_from_slice(&0x7e00u16.to_le_bytes());
        let mut out = [123.0; 64];
        assert_eq!(
            decode(fmt, &raw, &mut out),
            Err(DecodeError::NonFiniteMetadata)
        );
        assert_eq!(out, [123.0; 64]);
    }
}
