//! Keep connections busy with one request and count the answers.
//! rustc -O main.rs && ./main PORT PATH BODY CONNECTIONS SECONDS
use std::io::{Read, Write};
use std::net::TcpStream;
use std::time::{Duration, Instant};

/// One whole response, by its declared length. Returns false unless it is 200.
fn answer(stream: &mut TcpStream, buffer: &mut Vec<u8>) -> bool {
    buffer.clear();
    let mut part = [0; 4096];
    loop {
        let size = stream.read(&mut part).expect("an answer");
        assert!(size > 0, "closed after {}", String::from_utf8_lossy(buffer));
        buffer.extend_from_slice(&part[..size]);
        let Some(end) = buffer.windows(4).position(|w| w == b"\r\n\r\n") else {
            continue;
        };
        let head = String::from_utf8_lossy(&buffer[..end]).to_lowercase();
        let length = head
            .lines()
            .find_map(|line| line.strip_prefix("content-length:"))
            .expect("a length");
        if buffer.len() >= end + 4 + length.trim().parse::<usize>().unwrap() {
            return buffer.starts_with(b"HTTP/1.1 200");
        }
    }
}

fn main() {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let (port, path, body) = (&args[0], &args[1], &args[2]);
    let connections: usize = args[3].parse().unwrap();
    let length = Duration::from_secs_f64(args[4].parse().unwrap());
    let request = format!(
        "POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/json\r\n\
         Content-Length: {}\r\n\r\n{body}",
        body.len()
    );
    let start = Instant::now();
    let workers: Vec<_> = (0..connections)
        .map(|_| {
            let (request, address) = (request.clone(), format!("127.0.0.1:{port}"));
            std::thread::spawn(move || {
                let mut stream = TcpStream::connect(address).unwrap();
                stream.set_nodelay(true).unwrap();
                let (mut times, mut buffer) = (Vec::new(), Vec::new());
                while start.elapsed() < length {
                    let sent = Instant::now();
                    stream.write_all(request.as_bytes()).unwrap();
                    assert!(
                        answer(&mut stream, &mut buffer),
                        "{}",
                        String::from_utf8_lossy(&buffer)
                    );
                    times.push(sent.elapsed().as_secs_f64() * 1e6);
                }
                times
            })
        })
        .collect();
    let mut times: Vec<_> = workers.into_iter().flat_map(|w| w.join().unwrap()).collect();
    times.sort_by(f64::total_cmp);
    println!(
        "{:.0} {:.0} {:.0}",
        times.len() as f64 / start.elapsed().as_secs_f64(),
        times[times.len() / 2],
        times[times.len() * 99 / 100]
    );
}
