fn to_float(xs: &[Self], ys: &mut [f32]) {
    let half = Self::BLCK_SIZE / 2;

    for (block, row) in xs.iter().zip(ys.chunks_exact_mut(Self::BLCK_SIZE)) {
        let d = block.d.to_f32();

        for (j, &q) in block.qs.iter().enumerate() {
            let x0 = i32::from(q & 0x0f) - 8;
            let x1 = i32::from(q >> 4) - 8;

            row[j] = (x0 as f32) * d;
            row[j + half] = (x1 as f32) * d;
        }
    }
}
