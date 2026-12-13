fn to_float(xs: &[Self], ys: &mut [f32]) {
    assert_eq!(ys.len(), xs.len() * Self::BLCK_SIZE);

    for (block, row) in xs.iter().zip(ys.chunks_exact_mut(Self::BLCK_SIZE)) {
        let d = block.d.to_f32();
        for (&q, y) in block.qs.iter().zip(row.iter_mut()) {
            *y = (q as f32) * d;
        }
    }
}
