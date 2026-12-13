fn to_float(xs: &[Self], ys: &mut [f32]) {
    assert_eq!(ys.len(), xs.len() * Self::BLCK_SIZE);
    let half = Self::BLCK_SIZE / 2;

    for (x, y) in xs.iter().zip(ys.chunks_exact_mut(Self::BLCK_SIZE)) {
        let d = x.d.to_f32();
        let qh = u32::from_le_bytes(x.qh);

        for (j, &q) in x.qs.iter().enumerate() {
            let xh_0 = (((qh >> j) & 1) << 4) as u8;
            let xh_1 = ((qh >> (j + 12)) & 0x10) as u8;
            let x0 = i32::from((q & 0x0f) | xh_0) - 16;
            let x1 = i32::from((q >> 4) | xh_1) - 16;

            y[j] = (x0 as f32) * d;
            y[j + half] = (x1 as f32) * d;
        }
    }
}
