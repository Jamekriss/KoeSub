import json, subprocess, time, sys, os, urllib.request
import settings as _st

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = str(_st.model_path('runtime', 'llamacpp', 'llama-server.exe'))
MODEL = os.environ.get('HMT_MODEL', str(_st.model_path('mt', 'Hy-MT3-30B-A3B-IQ2.gguf')))
EXTRA = sys.argv[1:]          # e.g. -ngl 99 --n-cpu-moe 40
PORT = int(os.environ.get('HMT_PORT', '8099'))

SYS = ("你是资深日语字幕组翻译 把日文译成简体中文 只输出译文 不加句号感叹号 意群之间用一个空格分隔")

SENTS = [
    ("もう誰にも負けない", "不再输给任何人"),
    ("遠回りしてでも信じてみたい", "即使绕远路 也想试着去相信"),
    ("そっと目覚める", "悄悄睁开眼"),
    ("あなたのことを思う", "想着你"),
    ("心が強くなれる", "内心就能变得坚强"),
    ("どうして声が遠く届かない", "为什么声音传不到远方"),
    ("泣いたって いつかきっと 届くよ", "就算哭泣 总有一天 一定会传达给你"),
    ("Sing! Sing! Sing! for you", None),
]
if os.environ.get('HMT_QUICK'):
    SENTS = SENTS[:3]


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


def ask(prompt, n=80):
    body = json.dumps({"prompt": prompt, "n_predict": n, "temperature": 0.3,
                       "top_p": 0.9, "repeat_penalty": 1.05,
                       "stop": ["\n\n", "</s>", "<|im_end|>"]}).encode()
    req = urllib.request.Request(f'http://127.0.0.1:{PORT}/completion', data=body,
                                 headers={'Content-Type': 'application/json'})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=600) as r:
        d = json.loads(r.read())
    el = time.time() - t0
    return d.get('content', '').strip(), el, d.get('tokens_predicted', 0)


print(f"模型 {os.path.basename(MODEL)}  参数 {' '.join(EXTRA) or '(默认 CPU)'}", flush=True)
t0 = time.time()
cmd = [BIN, '-m', MODEL, '-c', '2048', '-t', '6', '--host', '127.0.0.1',
       '--port', str(PORT), '--jinja', '-fa', 'auto', '--no-warmup'] + EXTRA
proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
try:
    if not wait_ready():
        print("加载失败/超时")
        if proc.poll() is not None:
            print((proc.stderr.read(8000) or b'').decode('utf-8', 'ignore')[-2500:])
        sys.exit(1)
    print(f"加载 {time.time()-t0:.1f}s\n", flush=True)
    tot = 0; toks = 0
    for ja, ref in SENTS:
        p = f"<|im_start|>system\n{SYS}<|im_end|>\n<|im_start|>user\n{ja}<|im_end|>\n<|im_start|>assistant\n"
        out, el, ntok = ask(p)
        tot += el; toks += ntok
        print(f"[{el:5.1f}s {ntok:3d}tok] {ja}")
        print(f"   → {out}")
        if ref:
            print(f"   参 {ref}")
        sys.stdout.flush()
    print(f"\n合计 {tot:.1f}s  平均 {tot/len(SENTS):.2f}s/句  {toks/max(tot,0.1):.2f} tok/s")
finally:
    proc.terminate()
    try:
        proc.wait(10)
    except Exception:
        proc.kill()
