#![forbid(unsafe_code)]
use quant_rows::{decode, Format};
use std::fs::File;
use std::io::{self, BufReader, BufWriter, Read, Seek, SeekFrom, Write};

fn invalid(msg: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, msg)
}
struct Reader {
    file: BufReader<File>,
    len: u64,
}
impl Reader {
    fn bytes<const N: usize>(&mut self) -> io::Result<[u8; N]> {
        let mut b = [0; N];
        self.file.read_exact(&mut b)?;
        Ok(b)
    }
    fn u32(&mut self) -> io::Result<u32> {
        Ok(u32::from_le_bytes(self.bytes()?))
    }
    fn u64(&mut self) -> io::Result<u64> {
        Ok(u64::from_le_bytes(self.bytes()?))
    }
    fn skip(&mut self, n: u64) -> io::Result<()> {
        let end = self
            .file
            .stream_position()?
            .checked_add(n)
            .filter(|&x| x <= self.len)
            .ok_or_else(|| invalid("truncated metadata"))?;
        self.file.seek(SeekFrom::Start(end))?;
        Ok(())
    }
    fn name(&mut self) -> io::Result<String> {
        let n = self.u64()?;
        if n > 65536 {
            return Err(invalid("name too long"));
        }
        let mut b = vec![0; n as usize];
        self.file.read_exact(&mut b)?;
        String::from_utf8(b).map_err(|_| invalid("invalid name"))
    }
    fn skip_values(&mut self, ty: u32, n: u64) -> io::Result<()> {
        let size = match ty {
            0 | 1 | 7 => 1,
            2 | 3 => 2,
            4..=6 => 4,
            10..=12 => 8,
            8 => {
                for _ in 0..n {
                    let len = self.u64()?;
                    self.skip(len)?;
                }
                return Ok(());
            }
            _ => return Err(invalid("unsupported metadata value type")),
        };
        self.skip(
            n.checked_mul(size)
                .ok_or_else(|| invalid("metadata size overflow"))?,
        )
    }
}
fn run() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    if args.len() != 2 {
        return Err("usage: quant-rows MODEL.gguf TENSOR > tensor.f32le".into());
    }
    let file = File::open(&args[0])?;
    let mut r = Reader {
        len: file.metadata()?.len(),
        file: BufReader::new(file),
    };
    if r.bytes::<4>()? != *b"GGUF" || !matches!(r.u32()?, 2 | 3) {
        return Err(invalid("expected little-endian GGUF v2/v3").into());
    }
    let tensors = r.u64()?;
    let metadata = r.u64()?;
    let mut alignment = 32u64;
    for _ in 0..metadata {
        let key = r.name()?;
        let ty = r.u32()?;
        if key == "general.alignment" {
            if ty != 4 {
                return Err(invalid("invalid alignment type").into());
            }
            alignment = r.u32()? as u64;
            if !alignment.is_power_of_two() {
                return Err(invalid("invalid alignment").into());
            }
        } else if ty == 9 {
            let element = r.u32()?;
            let count = r.u64()?;
            r.skip_values(element, count)?;
        } else {
            r.skip_values(ty, 1)?;
        }
    }
    let mut selected = None;
    for _ in 0..tensors {
        let name = r.name()?;
        let rank = r.u32()?;
        if !(1..=4).contains(&rank) {
            return Err(invalid("invalid rank").into());
        }
        let first = r.u64()?;
        let mut n = first;
        for _ in 1..rank {
            n = n
                .checked_mul(r.u64()?)
                .ok_or_else(|| invalid("shape overflow"))?;
        }
        let ty = r.u32()?;
        let off = r.u64()?;
        if Some(name.as_str()) == args[1].to_str() {
            if selected.is_some() || first % 32 != 0 || n == 0 || off % alignment != 0 {
                return Err(invalid("invalid target descriptor").into());
            }
            selected = Some((
                off,
                n / 32,
                Format::from_ggml_id(ty).ok_or_else(|| invalid("unsupported tensor type"))?,
            ));
        }
    }
    let (off, blocks, fmt) = selected.ok_or_else(|| invalid("tensor not found"))?;
    let start = r
        .file
        .stream_position()?
        .checked_add(alignment - 1)
        .map(|x| x & !(alignment - 1))
        .and_then(|base| base.checked_add(off))
        .ok_or_else(|| invalid("offset overflow"))?;
    let width = fmt.block_bytes();
    blocks
        .checked_mul(width as u64)
        .and_then(|n| start.checked_add(n))
        .filter(|&e| e <= r.len)
        .ok_or_else(|| invalid("truncated tensor"))?;
    r.file.seek(SeekFrom::Start(start))?;
    let mut out = BufWriter::new(io::stdout().lock());
    let mut input = vec![0; 1024 * width];
    let mut floats = vec![0.; 1024 * 32];
    let mut remain = blocks;
    while remain != 0 {
        let n = remain.min(1024) as usize;
        let b = &mut input[..n * width];
        let values = &mut floats[..n * 32];
        r.file.read_exact(b)?;
        decode(fmt, b, values)?;
        for v in values {
            out.write_all(&v.to_le_bytes())?;
        }
        remain -= n as u64;
    }
    out.flush()?;
    Ok(())
}
fn main() {
    if let Err(err) = run() {
        eprintln!("quant-rows: {err}");
        std::process::exit(1);
    }
}
