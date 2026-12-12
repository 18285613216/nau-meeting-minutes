"""轻量"说话人编号"：MFCC 特征 + KMeans 聚类 + 轮廓系数选 k，纯 numpy。

为什么不用 pyannote：要下载几百 MB 模型和 HF token，比赛现场不保险。
这套方法只回答一个问题：这段录音里大概有几个不同的声音，各句属于谁。
准确率有限（同音色、串音、笑声都会干扰），所以结果只用来给逐字稿预填编号 1/2/3，
再由用户映射成人名并人工校对——不自动拿它当"已确认的发言人"。
"""
from __future__ import annotations

import numpy as np

SR = 16000
FRAME = 400   # 25ms
HOP = 160     # 10ms
NFFT = 512
N_MELS = 26
N_CEPS = 13

_MEL = None
_DCT = None


def _mel_bank() -> np.ndarray:
    global _MEL
    if _MEL is None:
        def hz2mel(f):
            return 2595.0 * np.log10(1.0 + f / 700.0)

        def mel2hz(m):
            return 700.0 * (10 ** (m / 2595.0) - 1.0)

        max_mel = hz2mel(SR / 2)
        pts = mel2hz(np.linspace(0, max_mel, N_MELS + 2))
        bins = np.floor((NFFT + 1) * pts / SR).astype(int)
        bank = np.zeros((N_MELS, NFFT // 2 + 1), dtype=np.float64)
        for i in range(N_MELS):
            left, center, right = bins[i], bins[i + 1], bins[i + 2]
            for j in range(left, center):
                if center > left:
                    bank[i, j] = (j - left) / (center - left)
            for j in range(center, right):
                if right > center:
                    bank[i, j] = (right - j) / (right - center)
        _MEL = bank
    return _MEL


def _dct_matrix() -> np.ndarray:
    global _DCT
    if _DCT is None:
        n = N_MELS
        k = np.arange(N_CEPS)[:, None]
        m = np.arange(n)[None, :]
        _DCT = np.cos(np.pi * k * (2 * m + 1) / (2 * n)) * np.sqrt(2.0 / n)
    return _DCT


def load_pcm(path) -> np.ndarray:
    """用 PyAV 解码成 16k 单声道 float32。"""
    import av

    chunks: list[np.ndarray] = []
    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        res = av.AudioResampler(format="flt", layout="mono", rate=SR)
        for frame in container.decode(stream):
            for out in res.resample(frame):
                chunks.append(np.asarray(out.to_ndarray(), dtype=np.float32).reshape(-1))
        for out in res.resample(None):
            chunks.append(np.asarray(out.to_ndarray(), dtype=np.float32).reshape(-1))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks)


def _mfcc(x: np.ndarray) -> np.ndarray:
    if len(x) < FRAME:
        x = np.pad(x, (0, FRAME - len(x)))
    frames = 1 + (len(x) - FRAME) // HOP
    idx = np.arange(FRAME)[None, :] + HOP * np.arange(frames)[:, None]
    win = x[idx] * np.hamming(FRAME)[None, :]
    power = np.abs(np.fft.rfft(win, NFFT)) ** 2
    logmel = np.log(power @ _mel_bank().T + 1e-10)
    ceps = logmel @ _dct_matrix().T  # (frames, 13)
    return ceps[:, 1:]  # 丢掉能量项


def _segment_vector(pcm: np.ndarray, start: float, end: float) -> np.ndarray:
    a = max(0, int(start * SR))
    b = min(len(pcm), int(end * SR))
    if b - a < FRAME:
        return np.zeros(2 * (N_CEPS - 1), dtype=np.float64)
    c = _mfcc(pcm[a:b])
    return np.concatenate([c.mean(axis=0), c.std(axis=0)])


def _kmeans(x: np.ndarray, k: int, rng: np.random.Generator, iters: int = 40):
    centers = [x[rng.integers(len(x))]]
    for _ in range(k - 1):
        d = np.min([((x - c) ** 2).sum(axis=1) for c in centers], axis=0) + 1e-9
        centers.append(x[rng.choice(len(x), p=d / d.sum())])
    c = np.array(centers)
    labels = np.zeros(len(x), dtype=int)
    for _ in range(iters):
        d = ((x[:, None, :] - c[None, :, :]) ** 2).sum(axis=2)
        labels = d.argmin(axis=1)
        new = np.array([x[labels == j].mean(axis=0) if (labels == j).any() else c[j] for j in range(k)])
        if np.allclose(new, c):
            c = new
            break
        c = new
    inertia = float(((x - c[labels]) ** 2).sum())
    return labels, inertia, c


def _silhouette(x: np.ndarray, labels: np.ndarray) -> float:
    d = np.sqrt(((x[:, None, :] - x[None, :, :]) ** 2).sum(axis=2))
    scores = []
    for i in range(len(x)):
        same = labels == labels[i]
        same[i] = False
        if not same.any():
            continue
        a = d[i, same].mean()
        others = [d[i, labels == j].mean() for j in set(labels) if j != labels[i]]
        if not others:
            continue
        b = min(others)
        scores.append((b - a) / max(a, b) if max(a, b) > 0 else 0.0)
    return float(np.mean(scores)) if scores else -1.0


def _block_labels(pcm: np.ndarray, k: int | None) -> tuple[np.ndarray, np.ndarray, int, float]:
    """把整段音频按 0.5s 窗、0.25s 步切成块，聚类；返回 (块起点秒, 块标签, k, 轮廓系数)。"""
    ceps = _mfcc(pcm)
    win, hop = 50, 25
    starts = np.arange(0, max(1, len(ceps) - win), hop)
    feats = np.array([
        np.concatenate([ceps[i:i + win].mean(axis=0), ceps[i:i + win].std(axis=0)])
        for i in starts
    ])
    feats = (feats - feats.mean(axis=0)) / (feats.std(axis=0) + 1e-9)
    n = len(feats)
    if n < 4:
        return starts / 100.0, np.zeros(n, dtype=int), 1, 0.0

    rng = np.random.default_rng(7)
    if k:
        k = max(1, min(int(k), n - 1))
        labels, _, _ = _kmeans(feats, k, rng)
        return starts / 100.0, labels, k, _silhouette(feats, labels)

    best = (1, np.zeros(n, dtype=int), -1.0)
    for kk in range(2, min(6, n - 1) + 1):
        labels, _, _ = _kmeans(feats, kk, rng)
        if len(set(labels)) < kk:
            continue
        score = _silhouette(feats, labels) - 0.02 * (kk - 2)  # 轻微惩罚，避免越分越碎
        if score > best[2]:
            best = (kk, labels, score)
    return starts / 100.0, best[1], best[0], best[2]


def speech_chunks(pcm: np.ndarray, min_silence: float = 0.25, min_speech: float = 0.3) -> list[tuple[float, float]]:
    """按能量静音把整段录音切成"一句话"级别的小段（不含文本，只给时间范围）。"""
    win, hop = 400, 160
    sr = SR
    n = 1 + max(0, (len(pcm) - win)) // hop
    if n <= 0:
        return []
    rms = np.array([np.sqrt(np.mean(pcm[i * hop:i * hop + win] ** 2)) for i in range(n)])
    thr = max(np.percentile(rms, 20) * 1.6, 1e-4)
    voiced = rms > thr

    chunks: list[tuple[float, float]] = []
    start = None
    last_voice = 0.0
    for i, v in enumerate(voiced):
        t = i * hop / sr
        if v:
            if start is None:
                start = t
            last_voice = t + win / sr
        elif start is not None and (t - last_voice) >= min_silence:
            if last_voice - start >= min_speech:
                chunks.append((round(start, 2), round(last_voice, 2)))
            start = None
    if start is not None and last_voice - start >= min_speech:
        chunks.append((round(start, 2), round(last_voice, 2)))
    return chunks


def utterances_from_segments(segments: list[dict], chunks: list[tuple[float, float]]) -> list[dict]:
    """把 whisper 的分句按"静音切出来的一句话"重新归组：一句话里的文字拼成一条。

    归属用"句子中点落在哪个 chunk"判断，避免一句话被相邻两个 chunk 重复收录。
    """
    buckets: list[list[str]] = [[] for _ in chunks]
    for seg in segments:
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        mid = (float(seg.get("start", 0)) + float(seg.get("end", 0))) / 2
        best = None
        for i, (a, b) in enumerate(chunks):
            if a <= mid < b or (b - a) > 0 and abs(mid - (a + b) / 2) < 0.01:
                best = i
                break
        if best is None:
            best = min(range(len(chunks)), key=lambda i: abs(mid - sum(chunks[i]) / 2))
        buckets[best].append(text)

    out: list[dict] = []
    for (a, b), texts in zip(chunks, buckets):
        if not texts:
            continue
        out.append({"start": a, "end": b, "text": "".join(texts)})
    return out


def _pitch_track(pcm: np.ndarray) -> np.ndarray:
    """逐帧基频（Hz），无声/清音为 nan。用来区分嗓音高低，比纯 MFCC 稳。"""
    win, hop = 640, 160
    n = 1 + max(0, len(pcm) - win) // hop
    if n <= 0:
        return np.array([])
    idx = np.arange(win)[None, :] + hop * np.arange(n)[:, None]
    frames = pcm[idx] * np.hanning(win)[None, :]
    spec = np.fft.rfft(frames, 2 * win)
    ac = np.fft.irfft(np.abs(spec) ** 2, axis=1)[:, :win]
    ac[:, 0] = 0
    lo, hi = int(SR / 350), int(SR / 60)
    band = ac[:, lo:hi]
    peak = band.argmax(axis=1) + lo
    strength = band.max(axis=1) / (ac.max(axis=1) + 1e-9)
    f0 = SR / peak
    f0[strength < 0.25] = np.nan
    return f0


def _utterance_features(pcm: np.ndarray, units: list[dict]) -> np.ndarray:
    """每条一句话的声学特征：MFCC 均值/标准差 + 音高（基频中位数）。"""
    f0 = _pitch_track(pcm)
    rows = []
    for u in units:
        a, b = float(u.get("start", 0)), float(u.get("end", 0))
        base = _segment_vector(pcm, a, b)
        seg = f0[int(a * 100):int(b * 100)] if f0.size else np.array([])
        voiced = seg[~np.isnan(seg)] if seg.size else np.array([])
        pitch = float(np.log(np.median(voiced))) if voiced.size > 3 else np.nan
        rows.append(np.append(base, pitch))
    feats = np.array(rows)
    pitch_col = feats[:, -1]
    mask = ~np.isnan(pitch_col)
    if mask.any():
        pitch_col[~mask] = np.nanmean(pitch_col)
        feats[:, -1] = pitch_col
    else:
        feats[:, -1] = 0.0
    feats = (feats - feats.mean(axis=0)) / (feats.std(axis=0) + 1e-9)
    feats[:, -1] *= 2.0  # 音高权重加倍：实验里它最能分开不同人
    return feats


def _block_labels(pcm: np.ndarray, k: int | None) -> tuple[np.ndarray, np.ndarray, int, float]:
    """把整段音频按 0.5s 窗、0.25s 步切成块，聚类；返回 (块起点秒, 块标签, k, 轮廓系数)。"""
    ceps = _mfcc(pcm)
    win, hop = 50, 25
    starts = np.arange(0, max(1, len(ceps) - win), hop)
    feats = np.array([
        np.concatenate([ceps[i:i + win].mean(axis=0), ceps[i:i + win].std(axis=0)])
        for i in starts
    ])
    feats = (feats - feats.mean(axis=0)) / (feats.std(axis=0) + 1e-9)
    n = len(feats)
    if n < 4:
        return starts / 100.0, np.zeros(n, dtype=int), 1, 0.0

    rng = np.random.default_rng(7)
    if k:
        k = max(1, min(int(k), n - 1))
        labels, _, _ = _kmeans(feats, k, rng)
        return starts / 100.0, labels, k, _silhouette(feats, labels)

    best = (1, np.zeros(n, dtype=int), -1.0)
    for kk in range(2, min(6, n - 1) + 1):
        labels, _, _ = _kmeans(feats, kk, rng)
        if len(set(labels)) < kk:
            continue
        score = _silhouette(feats, labels) - 0.02 * (kk - 2)  # 轻微惩罚，避免越分越碎
        if score > best[2]:
            best = (kk, labels, score)
    return starts / 100.0, best[1], best[0], best[2]


def speech_chunks(pcm: np.ndarray, min_silence: float = 0.25, min_speech: float = 0.3) -> list[tuple[float, float]]:
    """按能量静音把整段录音切成"一句话"级别的小段（不含文本，只给时间范围）。"""
    win, hop = 400, 160
    sr = SR
    n = 1 + max(0, (len(pcm) - win)) // hop
    if n <= 0:
        return []
    rms = np.array([np.sqrt(np.mean(pcm[i * hop:i * hop + win] ** 2)) for i in range(n)])
    thr = max(np.percentile(rms, 20) * 1.6, 1e-4)
    voiced = rms > thr

    chunks: list[tuple[float, float]] = []
    start = None
    last_voice = 0.0
    for i, v in enumerate(voiced):
        t = i * hop / sr
        if v:
            if start is None:
                start = t
            last_voice = t + win / sr
        elif start is not None and (t - last_voice) >= min_silence:
            if last_voice - start >= min_speech:
                chunks.append((round(start, 2), round(last_voice, 2)))
            start = None
    if start is not None and last_voice - start >= min_speech:
        chunks.append((round(start, 2), round(last_voice, 2)))
    return chunks


def utterances_from_segments(segments: list[dict], chunks: list[tuple[float, float]]) -> list[dict]:
    """把 whisper 的分句按"静音切出来的一句话"重新归组：同一句里的文字拼成一条。"""
    out: list[dict] = []
    for a, b in chunks:
        texts = [s.get("text", "").strip() for s in segments
                 if s.get("start", 0) < b and s.get("end", 0) > a and s.get("text")]
        text = "".join(t for t in texts if t)
        if not text:
            continue
        out.append({"start": a, "end": b, "text": text})
    return out


def assign_speakers(segments: list[dict], pcm_path, k_hint: int | None = None) -> dict:
    """给每一句标 1..k 的编号（按首次出现排序）。任何失败都退化成单人，绝不阻断转写。

    k_hint：用户自己填的"几个人说话"，比自动猜准；不填就用轮廓系数猜。
    结果只当作预填编号，最终以人工映射和校对为准。
    """
    n = len(segments)
    if n == 0:
        return {"segments": segments, "speaker_count": 0, "method": "none"}
    if n < 3 and not k_hint:
        for s in segments:
            s["speaker"] = 1
        return {"segments": segments, "speaker_count": 1, "method": "single"}

    try:
        pcm = load_pcm(pcm_path)
        feats = _utterance_features(pcm, segments)
        rng = np.random.default_rng(7)

        if k_hint:
            k = max(1, min(int(k_hint), n))
            if k == 1:
                for s in segments:
                    s["speaker"] = 1
                return {"segments": segments, "speaker_count": 1, "method": "hint-1"}
            labels, inertia, _ = _kmeans(feats, k, rng)
            score = _silhouette(feats, labels)
        else:
            best = (1, None, -1.0)
            for kk in range(2, min(6, n - 1) + 1):
                lab, _, _ = _kmeans(feats, kk, rng)
                if len(set(lab)) < kk:
                    continue
                sc = _silhouette(feats, lab) - 0.02 * (kk - 2)
                if sc > best[2]:
                    best = (kk, lab, sc)
            k, labels, score = best
            if labels is None or score < 0.08:
                k, labels = 1, np.zeros(n, dtype=int)

        order: dict[int, int] = {}
        for lab in labels:
            order.setdefault(int(lab), len(order) + 1)
        for seg, lab in zip(segments, labels):
            seg["speaker"] = order[int(lab)]
        return {
            "segments": segments,
            "speaker_count": len(order),
            "method": "mfcc-pitch-kmeans",
            "silhouette": round(float(score), 3),
        }
    except Exception as exc:  # noqa: BLE001 - 聚类失败不能影响转写结果
        for s in segments:
            s["speaker"] = 1
        return {"segments": segments, "speaker_count": 1, "method": "fallback", "error": f"{type(exc).__name__}: {exc}"}


def format_numbered(segments: list[dict]) -> str:
    """把分段拼成逐字稿：同一发言人连续的话并成一段，行首是编号。"""
    lines: list[str] = []
    cur: int | None = None
    buf: list[str] = []
    for s in segments:
        text = (s.get("text") or "").strip()
        if not text:
            continue
        speaker = int(s.get("speaker") or 1)
        if speaker != cur:
            if buf:
                lines.append(f"{cur}：{''.join(buf)}")
            cur, buf = speaker, [text]
        else:
            buf.append(text)
    if buf:
        lines.append(f"{cur}：{''.join(buf)}")
    return "\n".join(lines)

def merge_turns(segments: list[dict], max_gap: float = 1.2) -> list[dict]:
    """同一发言人连续的分段并成一句，避免逐字稿被切成一行行短句。"""
    out: list[dict] = []
    for s in segments:
        text = (s.get("text") or "").strip()
        if not text:
            continue
        cur = dict(s)
        cur["text"] = text
        if out and out[-1].get("speaker") == cur.get("speaker") and cur.get("start", 0) - out[-1].get("end", 0) <= max_gap:
            out[-1]["text"] = out[-1]["text"].rstrip("，,。.") + "，" + text
            out[-1]["end"] = cur.get("end", out[-1].get("end"))
        else:
            out.append(cur)
    return out

def smooth_short_turns(segments: list[dict], min_dur: float = 1.6) -> list[dict]:
    """短句夹在两个同说话人之间时，多半是切句错位，改回邻居的编号。

    whisper 的分段不等于说话轮次：一句"公司已经批准"常被切成独立分段，
    MFCC 一抖就判成另一个人。这类短段只做"就近归并"，不改长段。
    """
    segs = [dict(x) for x in segments]
    changed = True
    rounds = 0
    while changed and rounds < 3:
        changed = False
        rounds += 1
        for i in range(1, len(segs) - 1):
            cur = segs[i]
            dur = float(cur.get("end", 0)) - float(cur.get("start", 0))
            if dur >= min_dur:
                continue
            prev_spk = segs[i - 1].get("speaker")
            next_spk = segs[i + 1].get("speaker")
            if prev_spk == next_spk and cur.get("speaker") != prev_spk:
                cur["speaker"] = prev_spk
                changed = True
    return segs

