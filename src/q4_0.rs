use super::*;

impl BlockQ4_0 {
    pub(super) fn to_float(xs: &[Self], ys: &mut [f32]) {
        let qk = Self::BLCK_SIZE;
        assert_eq!(ys.len() % qk, 0);
        assert_eq!(ys.len() / qk, xs.len());

        for (x, y) in xs.iter().zip(ys.chunks_exact_mut(qk)) {
            let d = x.d.to_f32();

            for (j, &q) in x.qs.iter().enumerate() {
                let x0 = i32::from(q & 0x0f) - 8;
                let x1 = i32::from(q >> 4) - 8;

                y[j] = (x0 as f32) * d;
                y[j + qk / 2] = (x1 as f32) * d;
            }
        }
    }
}
