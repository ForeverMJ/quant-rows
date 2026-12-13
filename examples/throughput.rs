use quant_rows::{decode, Format::*};
use std::{hint::black_box, time::Instant};
fn main() {
    for fmt in [Q4_0, Q4_1, Q5_0, Q5_1, Q8_0] {
        let mut raw = vec![0x35; 65536 * fmt.block_bytes()];
        for block in raw.chunks_exact_mut(fmt.block_bytes()) {
            block[..2].copy_from_slice(&0x3c00u16.to_le_bytes());
        }
        let mut output = vec![0.; 65536 * 32];
        decode(fmt, &raw, &mut output).unwrap();
        let start = Instant::now();
        for _ in 0..32 {
            decode(fmt, black_box(&raw), black_box(&mut output)).unwrap();
            black_box(&output);
        }
        println!(
            "{fmt:?} {:.3} GiB/s input",
            raw.len() as f64 * 32. / 1073741824. / start.elapsed().as_secs_f64()
        );
    }
}
