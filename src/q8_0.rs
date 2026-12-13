use super::*;

impl BlockQ8_0 {
    pub(super) fn to_float(xs: &[Self], ys: &mut [f32]) {
        for (block, row) in xs.iter().zip(ys.chunks_exact_mut(Self::BLCK_SIZE)) {
            let d = block.d.to_f32();
            for (&q, y) in block.qs.iter().zip(row.iter_mut()) {
                *y = (q as f32) * d;
            }
        }
    }
}
