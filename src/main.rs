// SPDX-License-Identifier: GPL-2.0-only
//! 中文模块说明：多路图片、视频和真机YYUV回放的纯Rust命令行运行器。
use serde::{Deserialize, Serialize};
use std::{
    collections::BTreeMap,
    env, fs,
    io::{self, BufRead, BufReader, BufWriter, Read, Write},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::{Arc, Mutex, mpsc},
    thread,
    time::Instant,
};
use xp4_face::{
    Detection, Detector,
    model::{Job, Manifest, Model},
};

/// 中文类说明：一次CLI运行的输入、并发及输出选项。
struct Args {
    model: PathBuf,
    inputs: Vec<PathBuf>,
    manifest: Option<PathBuf>,
    output: PathBuf,
    workers: usize,
    processes: usize,
    fps: f64,
    limit: usize,
    repeat: usize,
    internal: bool,
}
impl Args {
    /// 方法说明：解析重复--input和线程／进程参数，默认读取项目相对路径中的模型。
    fn parse() -> Result<Self, String> {
        let mut out = Self {
            model: PathBuf::from("models/stock/model.json"),
            inputs: vec![],
            manifest: None,
            output: PathBuf::from("artifacts/results.json"),
            workers: 4,
            processes: 0,
            fps: 1.0,
            limit: usize::MAX,
            repeat: 1,
            internal: false,
        };
        let mut args = env::args().skip(1);
        while let Some(key) = args.next() {
            if key == "--internal-worker" {
                out.internal = true;
                continue;
            }
            if key == "--help" || key == "-h" {
                println!(
                    "xp4-face --manifest jobs.json | --input PATH [--input PATH ...]\n  --model model.json --output results.json|results.jsonl\n  --workers 4 --processes 0 --fps 1 --limit N --repeat N\n图片目录、图片、视频及.yyuv/.gray输入；--processes N选择N个独立Rust进程。"
                );
                std::process::exit(0);
            }
            let value = args.next().ok_or_else(|| format!("参数需要值：{key}"))?;
            match key.as_str() {
                "--model" => out.model = value.into(),
                "--input" => out.inputs.push(value.into()),
                "--manifest" => out.manifest = Some(value.into()),
                "--output" => out.output = value.into(),
                "--workers" => out.workers = value.parse().map_err(|_| "workers格式错误")?,
                "--processes" => out.processes = value.parse().map_err(|_| "processes格式错误")?,
                "--fps" => out.fps = value.parse().map_err(|_| "fps格式错误")?,
                "--limit" => out.limit = value.parse().map_err(|_| "limit格式错误")?,
                "--repeat" => out.repeat = value.parse().map_err(|_| "repeat格式错误")?,
                _ => return Err(format!("未知参数：{key}")),
            }
        }
        if out.workers == 0 {
            return Err("workers应大于0".into());
        }
        Ok(out)
    }
}

/// 中文类说明：排队的输入帧，视频由解码器直接提供灰度像素。
struct Frame {
    job: Job,
    luma: Option<Vec<u8>>,
}
impl Frame {
    /// 方法说明：直接读取YYUV亮度或调用现有FFmpeg解码图像，返回640×480灰度帧。
    fn pixels(&mut self) -> Result<Vec<u8>, String> {
        if let Some(value) = self.luma.take() {
            return Ok(value);
        }
        let bytes = if self.job.format == "yyuv" || self.job.format == "gray" {
            fs::read(&self.job.path).map_err(|e| e.to_string())?
        } else {
            let result=Command::new("ffmpeg").args(["-v","error","-nostdin","-threads","1","-i",&self.job.path,"-frames:v","1","-vf","scale=640:480:force_original_aspect_ratio=decrease,pad=640:480:(ow-iw)/2:(oh-ih)/2","-pix_fmt","gray","-threads","1","-f","rawvideo","pipe:1"])
                .output().map_err(|e|e.to_string())?;
            if !result.status.success() {
                return Err(String::from_utf8_lossy(&result.stderr).into_owned());
            }
            result.stdout
        };
        let expected = self.job.width * self.job.height;
        if self.job.format == "yyuv" {
            if bytes.len() != expected * 2 {
                return Err(format!("YYUV长度：{}，期望{}", bytes.len(), expected * 2));
            }
            Ok(bytes.chunks_exact(4).flat_map(|p| [p[0], p[1]]).collect())
        } else if bytes.len() == expected {
            Ok(bytes)
        } else {
            Err(format!("灰度长度：{}，期望{}", bytes.len(), expected))
        }
    }
}

/// 中文类说明：进程间一帧的元数据头，后接固定长度的原始灰度字节。
#[derive(Serialize, Deserialize)]
struct Wire {
    job: Job,
    bytes: usize,
}

/// 方法说明：作为长期子进程读取连续输入帧，复用模型并逐条输出检测结果。
fn internal(args: &Args) -> Result<(), String> {
    let model = Arc::new(Model::load(&args.model)?);
    let mut detector = Detector::new(model);
    let mut input = BufReader::new(io::stdin().lock());
    let mut output = BufWriter::new(io::stdout().lock());
    loop {
        let mut header = String::new();
        if input.read_line(&mut header).map_err(|e| e.to_string())? == 0 {
            break;
        }
        let wire: Wire = serde_json::from_str(&header).map_err(|e| e.to_string())?;
        let mut pixels = vec![0; wire.bytes];
        input.read_exact(&mut pixels).map_err(|e| e.to_string())?;
        let result = detector.detect(&wire.job, &pixels);
        serde_json::to_writer(&mut output, &result).map_err(|e| e.to_string())?;
        output.write_all(b"\n").map_err(|e| e.to_string())?;
        output.flush().map_err(|e| e.to_string())?;
    }
    Ok(())
}

/// 方法说明：持续维护一个Rust子进程，使用二进制帧输入和JSON结果输出。
fn process_worker(
    model: &Path,
    queue: Arc<Mutex<mpsc::Receiver<Frame>>>,
    results: mpsc::Sender<Result<Detection, String>>,
) -> Result<(), String> {
    let mut child = Command::new(env::current_exe().map_err(|e| e.to_string())?)
        .arg("--internal-worker")
        .arg("--model")
        .arg(model)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .spawn()
        .map_err(|e| e.to_string())?;
    let mut send = BufWriter::new(child.stdin.take().unwrap());
    let mut receive = BufReader::new(child.stdout.take().unwrap());
    loop {
        let frame = queue.lock().unwrap().recv();
        let Ok(mut frame) = frame else {
            break;
        };
        let result = (|| -> Result<Detection, String> {
            let pixels = frame.pixels()?;
            serde_json::to_writer(
                &mut send,
                &Wire {
                    job: frame.job,
                    bytes: pixels.len(),
                },
            )
            .map_err(|e| e.to_string())?;
            send.write_all(b"\n")
                .and_then(|_| send.write_all(&pixels))
                .and_then(|_| send.flush())
                .map_err(|e| e.to_string())?;
            let mut text = String::new();
            receive.read_line(&mut text).map_err(|e| e.to_string())?;
            serde_json::from_str(&text).map_err(|e| format!("子进程结果：{e}"))
        })();
        if results.send(result).is_err() {
            break;
        }
    }
    drop(send);
    let status = child.wait().map_err(|e| e.to_string())?;
    if status.success() {
        Ok(())
    } else {
        Err(format!("子进程退出：{status}"))
    }
}

/// 方法说明：构造一个普通文件输入任务，来源名保留完整输入路径。
fn file_job(path: &Path, source: &str, index: usize) -> Job {
    let extension = path
        .extension()
        .unwrap_or_default()
        .to_string_lossy()
        .to_lowercase();
    Job {
        id: path
            .file_stem()
            .unwrap_or_default()
            .to_string_lossy()
            .into_owned(),
        source_id: source.into(),
        path: path.to_string_lossy().into_owned(),
        format: if extension == "yyuv" {
            "yyuv".into()
        } else if extension == "gray" {
            "gray".into()
        } else {
            String::new()
        },
        width: 640,
        height: 480,
        request: None,
        scalar: 256,
        geometry: None,
        weights: None,
        threshold: None,
        frame_id: Some(index),
        timestamp_ms: None,
    }
}

/// 方法说明：递归收集目录图片及原始帧，按路径排序用于可复现批处理。
fn files(path: &Path, out: &mut Vec<PathBuf>) -> Result<(), String> {
    for entry in fs::read_dir(path).map_err(|e| e.to_string())? {
        let path = entry.map_err(|e| e.to_string())?.path();
        if path.is_dir() {
            files(&path, out)?;
        } else {
            let ext = path
                .extension()
                .unwrap_or_default()
                .to_string_lossy()
                .to_lowercase();
            if ["jpg", "jpeg", "png", "bmp", "yyuv", "gray"].contains(&ext.as_str()) {
                out.push(path);
            }
        }
    }
    Ok(())
}

/// 方法说明：单次解码整路视频并按fps抽帧，使用有界队列交给检测工作单元。
fn video(path: &Path, fps: f64, limit: usize, tx: mpsc::SyncSender<Frame>) -> Result<(), String> {
    let mut child=Command::new("ffmpeg").args(["-v","error","-nostdin","-threads","1","-i"]).arg(path).args(["-vf",&format!("fps={fps},scale=640:480:force_original_aspect_ratio=decrease,pad=640:480:(ow-iw)/2:(oh-ih)/2"),"-pix_fmt","gray","-threads","1","-f","rawvideo","pipe:1"])
        .stdout(Stdio::piped()).stderr(Stdio::inherit()).spawn().map_err(|e|e.to_string())?;
    let mut output = child.stdout.take().unwrap();
    let source = path.to_string_lossy();
    let mut completed_limit = true;
    for index in 0..limit {
        let mut pixels = vec![0; 640 * 480];
        match output.read_exact(&mut pixels) {
            Ok(()) => {}
            Err(e) if e.kind() == io::ErrorKind::UnexpectedEof => {
                completed_limit = false;
                break;
            }
            Err(e) => return Err(e.to_string()),
        }
        let mut job = file_job(path, &source, index);
        job.id = format!("{}#{index}", job.id);
        job.format = "gray".into();
        job.timestamp_ms = Some(index as f64 / fps * 1000.0);
        if tx
            .send(Frame {
                job,
                luma: Some(pixels),
            })
            .is_err()
        {
            break;
        }
    }
    if completed_limit {
        let _ = child.kill();
    }
    drop(output);
    let status = child.wait().map_err(|e| e.to_string())?;
    if completed_limit || status.success() {
        Ok(())
    } else {
        Err(format!("视频解码退出：{status}"))
    }
}

/// 方法说明：按百分位排序取值，汇总实际计算时长。
fn percentile(values: &[f64], fraction: f64) -> f64 {
    if values.is_empty() {
        return 0.0;
    }
    let mut sorted = values.to_vec();
    sorted.sort_by(f64::total_cmp);
    let p = (sorted.len() - 1) as f64 * fraction;
    let i = p.floor() as usize;
    sorted[i] + (sorted[(i + 1).min(sorted.len() - 1)] - sorted[i]) * (p - i as f64)
}

/// 方法说明：运行共享线程池或多个独立进程，并保存按来源和帧号排列的完整结果。
fn run(args: Args) -> Result<(), String> {
    let total_start = Instant::now();
    let model = Arc::new(Model::load(&args.model)?);
    let count = if args.processes > 0 {
        args.processes
    } else {
        args.workers
    };
    let (input_tx, input_rx) = mpsc::sync_channel::<Frame>(count * 2);
    let queue = Arc::new(Mutex::new(input_rx));
    let (result_tx, result_rx) = mpsc::channel();
    let mut handles = Vec::new();
    for _ in 0..count {
        let queue = queue.clone();
        let tx = result_tx.clone();
        let model = model.clone();
        let path = args.model.clone();
        let process = args.processes > 0;
        handles.push(thread::spawn(move || {
            if process {
                if let Err(e) = process_worker(&path, queue, tx.clone()) {
                    let _ = tx.send(Err(e));
                }
            } else {
                let mut detector = Detector::new(model);
                loop {
                    let frame = queue.lock().unwrap().recv();
                    let Ok(mut frame) = frame else {
                        break;
                    };
                    let result = frame
                        .pixels()
                        .map(|pixels| detector.detect(&frame.job, &pixels));
                    if tx.send(result).is_err() {
                        break;
                    }
                }
            }
        }));
    }
    drop(result_tx);
    let mut producers = Vec::new();
    if let Some(path) = &args.manifest {
        let manifest: Manifest =
            serde_json::from_slice(&fs::read(path).map_err(|e| e.to_string())?)
                .map_err(|e| e.to_string())?;
        let tx = input_tx.clone();
        let limit = args.limit;
        let repeat = args.repeat;
        producers.push(thread::spawn(move || -> Result<(), String> {
            // 中文说明：清单中的原视频帧号优先保留，缺省时使用输入顺序；重复轮次整体平移。
            let stride = manifest
                .jobs
                .iter()
                .enumerate()
                .map(|(index, job)| job.frame_id.unwrap_or(index))
                .max()
                .unwrap_or(0)
                + 1;
            for iteration in 0..repeat {
                for (index, mut job) in manifest.jobs.iter().take(limit).cloned().enumerate() {
                    job.frame_id = Some(job.frame_id.unwrap_or(index) + iteration * stride);
                    tx.send(Frame { job, luma: None })
                        .map_err(|e| e.to_string())?;
                }
            }
            Ok(())
        }));
    }
    for path in &args.inputs {
        let path = path.clone();
        let tx = input_tx.clone();
        let limit = args.limit;
        let fps = args.fps;
        producers.push(thread::spawn(move || -> Result<(), String> {
            let source = path.to_string_lossy().into_owned();
            if path.is_dir() {
                let mut paths = vec![];
                files(&path, &mut paths)?;
                paths.sort();
                for (i, p) in paths.iter().take(limit).enumerate() {
                    tx.send(Frame {
                        job: file_job(p, &source, i),
                        luma: None,
                    })
                    .map_err(|e| e.to_string())?;
                }
            } else {
                let extension = path
                    .extension()
                    .unwrap_or_default()
                    .to_string_lossy()
                    .to_lowercase();
                if ["mp4", "mov", "mkv", "avi", "webm"].contains(&extension.as_str()) {
                    video(&path, fps, limit, tx)?;
                } else {
                    tx.send(Frame {
                        job: file_job(&path, &source, 0),
                        luma: None,
                    })
                    .map_err(|e| e.to_string())?;
                }
            }
            Ok(())
        }));
    }
    drop(input_tx);
    let mut detections = Vec::new();
    let mut errors = Vec::new();
    for result in result_rx {
        match result {
            Ok(value) => detections.push(value),
            Err(e) => errors.push(e),
        }
    }
    for producer in producers {
        match producer.join() {
            Ok(Err(e)) => errors.push(e),
            Err(_) => errors.push("输入线程退出".into()),
            _ => {}
        }
    }
    for handle in handles {
        if handle.join().is_err() {
            errors.push("计算线程退出".into());
        }
    }
    let wall = total_start.elapsed().as_secs_f64();
    let times: Vec<f64> = detections.iter().map(|d| d.timing.total_ms).collect();
    let mut sources: BTreeMap<String, Vec<&Detection>> = BTreeMap::new();
    for frame in &detections {
        sources
            .entry(frame.source_id.clone())
            .or_default()
            .push(frame);
    }
    let per_source:BTreeMap<_,_>=sources.iter().map(|(name,frames)|{
        let times:Vec<f64>=frames.iter().map(|r|r.timing.total_ms).collect();
        (name,serde_json::json!({"frames":frames.len(),"faces":frames.iter().map(|r|r.faces.len()).sum::<usize>(),
            "median_ms":percentile(&times,0.5),"p95_ms":percentile(&times,0.95)}))
    }).collect();
    let summary = serde_json::json!({"frames":detections.len(),"faces":detections.iter().map(|d|d.faces.len()).sum::<usize>(),
        "workers":count,"mode":if args.processes>0{"processes"}else{"threads"},"wall_seconds":wall,"fps":detections.len() as f64/wall,
        "median_ms":percentile(&times,0.5),"p95_ms":percentile(&times,0.95),"per_source":per_source,"errors":errors});
    detections.sort_by(|a, b| {
        a.source_id
            .cmp(&b.source_id)
            .then(a.frame_id.cmp(&b.frame_id))
    });
    if let Some(parent) = args.output.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let mut file = BufWriter::new(fs::File::create(&args.output).map_err(|e| e.to_string())?);
    if args.output.extension().is_some_and(|e| e == "jsonl") {
        for value in &detections {
            serde_json::to_writer(&mut file, value).map_err(|e| e.to_string())?;
            file.write_all(b"\n").map_err(|e| e.to_string())?;
        }
        fs::write(
            args.output.with_extension("summary.json"),
            serde_json::to_vec_pretty(&summary).unwrap(),
        )
        .map_err(|e| e.to_string())?;
    } else {
        serde_json::to_writer(
            &mut file,
            &serde_json::json!({"summary":summary,"results":detections}),
        )
        .map_err(|e| e.to_string())?;
    }
    file.flush().map_err(|e| e.to_string())?;
    println!("{}", serde_json::to_string(&summary).unwrap());
    if errors.is_empty() {
        Ok(())
    } else {
        Err("部分输入处理失败，详见结果errors".into())
    }
}

/// 方法说明：启动普通运行器或内部常驻工作进程，错误写stderr并返回非零退出码。
fn main() {
    let result = Args::parse().and_then(|args| {
        if args.internal {
            internal(&args)
        } else {
            run(args)
        }
    });
    if let Err(error) = result {
        eprintln!("{error}");
        std::process::exit(1);
    }
}
