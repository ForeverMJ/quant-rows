use super::*;

impl BlockQ4_1 {
    pub(super) fn to_float(xs: &[Self], ys: &mut [f32]) {
        assert_eq!(ys.len(), xs.len() * Self::BLCK_SIZE);

        for (block, out) in xs.iter().zip(ys.chunks_exact_mut(Self::BLCK_SIZE)) {
            let d = block.d.to_f32();
            let m = block.m.to_f32();
            let (lo, hi) = out.split_at_mut(Self::BLCK_SIZE / 2);

            for (j, &q) in block.qs.iter().enumerate() {
                let p0 = f32::from(q & 0x0f) * d;
                let p1 = f32::from(q >> 4) * d;
                lo[j] = p0 + m;
                hi[j] = p1 + m;
            }
        }
    }
}
