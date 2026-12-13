fn to_float(xs: &[Self], ys: &mut [f32]) {
    let half = Self::BLCK_SIZE / 2;
    for (block, out) in xs.iter().zip(ys.chunks_exact_mut(Self::BLCK_SIZE)) {
        let d = block.d.to_f32();
        let m = block.m.to_f32();

        for (j, &q) in block.qs.iter().enumerate() {
            let low = f32::from(q & 0x0F) * d;
            let high = f32::from(q >> 4) * d;
            out[j] = low + m;
            out[j + half] = high + m;
        }
    }
}
