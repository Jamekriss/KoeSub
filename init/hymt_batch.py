import json, subprocess, time, sys, os, re, urllib.request
import settings as _st

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = str(_st.model_path('runtime', 'llamacpp', 'llama-server.exe'))
MODEL = str(_st.model_path('mt', 'Hy-MT3-30B-A3B-IQ2.gguf'))
PORT = 8099
SRT_IN = sys.argv[1]
OUT_ZH = sys.argv[2]
OUT_TXT = sys.argv[3] if len(sys.argv) > 3 else None

SYS = ("你是资深日语字幕组翻译 把日文歌词译成简体中文 只输出译文 "
       "不加句号感叹号 意群之间用一个空格分隔 留拟声词 英文歌词必须译成中文")


def fmt_zh(t):
    if not t:
        return t
    t = t.strip()
    for a, b in [('“', '「'), ('”', '」'), ('‘', '「'), ('’', '」'), ('"', '「')]:
        t = t.replace(a, b)
    t = re.sub(r"(?<!\d)\.(?!\d)", "", t)
    t = t.replace("。", "").replace("．", "")
    t = t.replace("！", "").replace("!", "")
    for ch in "，,、；;：:":
        t = t.replace(ch, " ")
    t = t.replace("　", " ").replace("\u00a0", " ")
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = t.replace("？", "?")
    t = re.sub(r"\?{2,}", "?", t)
    return t.strip()


def parse_srt(p):
    txt = open(p, encoding='utf-8-sig').read().replace('\r\n', '\n')
    out = []
    for blk in re.split(r'\n\s*\n', txt.strip()):
        ls = [x for x in blk.split('\n') if x.strip()]
        if len(ls) < 2:
            continue
        i = 0
        if ls[0].strip().isdigit():
            i = 1
        if i >= len(ls) or '-->' not in ls[i]:
            continue
        tm = ls[i].strip()
        body = ' '.join(x.strip() for x in ls[i+1:])
        out.append((tm, body))
    return out


def wait_ready(t=900):
    t0 = time.time()
    while time.time() - t0 < t:
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{PORT}/health', timeout=3) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


def ask(prompt, n=100):
    body = json.dumps({"prompt": prompt, "n_predict": n, "temperature": 0.25,
                       "top_p": 0.9, "repeat_penalty": 1.05,
                       "stop": ["\n\n", "\n", "</s>", "<|im_end|>"]}).encode()
    req = urllib.request.Request(f'http://127.0.0.1:{PORT}/completion', data=body,
                                 headers={'Content-Type': 'application/json'})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=900) as r:
        d = json.loads(r.read())
    return d.get('content', '').strip(), time.time() - t0


segs = parse_srt(SRT_IN)
print(f"读入 {len(segs)} 段：{os.path.basename(SRT_IN)}", flush=True)

proc = subprocess.Popen([BIN, '-m', MODEL, '-c', '2048', '-t', '6', '--host', '127.0.0.1',
                         '--port', str(PORT), '--jinja', '-fa', 'auto', '--no-warmup',
                         '-ngl', '99', '--n-cpu-moe', '40'],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    if not wait_ready():
        print("server 未就绪")
        sys.exit(1)
    # 预热
    print("预热中…", flush=True)
    t = time.time()
    ask(f"<|im_start|>system\n{SYS}<|im_end|>\n<|im_start|>user\nこんにちは<|im_end|>\n<|im_start|>assistant\n", 12)
    print(f"预热 {time.time()-t:.1f}s", flush=True)

    rows = []
    total = 0
    for k, (tm, ja) in enumerate(segs, 1):
        p = f"<|im_start|>system\n{SYS}<|im_end|>\n<|im_start|>user\n{ja}<|im_end|>\n<|im_start|>assistant\n"
        zh, el = ask(p)
        zh = fmt_zh(zh)
        total += el
        rows.append((tm, ja, zh))
        print(f"[{k:2d}/{len(segs)}] {el:5.1f}s  {ja}")
        print(f"        → {zh}", flush=True)

    with open(OUT_ZH, 'w', encoding='utf-8') as f:
        for i, (tm, ja, zh) in enumerate(rows, 1):
            f.write(f"{i}\n{tm}\n{zh}\n\n")
    if OUT_TXT:
        with open(OUT_TXT, 'w', encoding='utf-8') as f:
            for tm, ja, zh in rows:
                f.write(f"{ja}\n{zh}\n\n")
    print(f"\n完成 共 {total:.0f}s  平均 {total/len(segs):.2f}s/句")
    print(f"输出 {OUT_ZH}")
finally:
    proc.terminate()
    try:
        proc.wait(10)
    except Exception:
        proc.kill()
