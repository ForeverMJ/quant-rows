fn to_float(xs: &[Self], ys: &mut [f32]) {
    assert_eq!(ys.len(), xs.len() * Self::BLCK_SIZE);

    let half = Self::BLCK_SIZE / 2;
    for (block, out) in xs.iter().zip(ys.chunks_exact_mut(Self::BLCK_SIZE)) {
        let d = block.d.to_f32();
        let m = block.m.to_f32();
        let qh = u32::from_le_bytes(block.qh);

        for (j, &q) in block.qs.iter().enumerate() {
            let xh_0 = (((qh >> j) & 1) << 4) as u8;
            let xh_1 = (((qh >> (j + half)) & 1) << 4) as u8;
            let x0 = f32::from((q & 0x0f) | xh_0);
            let x1 = f32::from((q >> 4) | xh_1);

            let p0 = x0 * d;
            let p1 = x1 * d;
            out[j] = p0 + m;
            out[j + half] = p1 + m;
        }
    }
}
