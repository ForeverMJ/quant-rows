use super::*;

impl BlockQ5_1 {
    pub(super) fn to_float(xs: &[Self], ys: &mut [f32]) {
        let half = Self::BLCK_SIZE / 2;
        for (x, y) in xs.iter().zip(ys.chunks_exact_mut(Self::BLCK_SIZE)) {
            let d = x.d.to_f32();
            let m = x.m.to_f32();
            let qh = u32::from_le_bytes(x.qh);

            for (j, &q) in x.qs.iter().enumerate() {
                let xh_0 = (((qh >> j) & 1) << 4) as u8;
                let xh_1 = ((qh >> (j + 12)) & 0x10) as u8;
                let x0 = f32::from((q & 0x0f) | xh_0);
                let x1 = f32::from((q >> 4) | xh_1);

                let p0 = x0 * d;
                let p1 = x1 * d;
                y[j] = p0 + m;
                y[j + half] = p1 + m;
            }
        }
    }
}
