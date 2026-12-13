"""Run RobustVideoMatting over a clip and write the alpha matte (and,
optionally, RVM's predicted foreground colour).

Positional, not argparse, because every caller passes the same fixed order:

    python scripts/matte.py <RVM repo dir> <source video> <alpha out> \
        <width> <height> <downsample-ratio> <variant> <checkpoint> \
        [frame limit] [foreground-colour out]

e.g.

    python scripts/matte.py ~/RobustVideoMatting in.mp4 person.mkv \
        1080 1920 0.27 resnet50 rvm_resnet50.pth 0 person_fgr.mkv

`variant` is resnet50 or mobilenetv3. A frame limit of 0 means the whole clip.
"""
import sys, os, time, subprocess

if len(sys.argv) < 9 or sys.argv[1] in ("-h", "--help"):
    sys.exit(__doc__)

import numpy as np, torch
RVM = sys.argv[1]; SRC = sys.argv[2]; DST = sys.argv[3]
W, H = int(sys.argv[4]), int(sys.argv[5]); DSR = float(sys.argv[6])
VARIANT = sys.argv[7]; CKPT = sys.argv[8]
LIMIT = int(sys.argv[9]) if len(sys.argv) > 9 else 0
# Optional 11th arg: also write RVM's predicted FOREGROUND COLOUR.
# RVM returns (fgr, pha), not just an alpha. fgr is the subject's colour with
# the old background's contribution already estimated out of it -- i.e. edge
# decontamination, done by the model that produced the matte. Compositing the
# RAW plate through pha instead leaves the old background baked into every
# semi-transparent pixel: on this footage a motion-blurred hand came through
# as a dark-green ghost against a new background, because the grass behind it
# is still physically present in those pixels. Using fgr removes that.
FGR = sys.argv[10] if len(sys.argv) > 10 else None
sys.path.insert(0, RVM)
from model import MattingNetwork

torch.set_num_threads(4); torch.set_grad_enabled(False)
net = MattingNetwork(VARIANT).eval()
net.load_state_dict(torch.load(CKPT, map_location='cpu', weights_only=True))

rd = subprocess.Popen(['ffmpeg','-v','error','-i',SRC,'-f','rawvideo','-pix_fmt','rgb24','-'],
                      stdout=subprocess.PIPE)
wr = subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','gray',
                       '-s',f'{W}x{H}','-r','30','-i','-','-c:v','ffv1','-level','3','-pix_fmt','gray',DST], stdin=subprocess.PIPE)
wf = None
if FGR:
    wf = subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24',
                           '-s',f'{W}x{H}','-r','30','-i','-','-c:v','ffv1','-level','3','-pix_fmt','gbrp',FGR], stdin=subprocess.PIPE)
rec = [None]*4
n = 0; t0 = time.time()
fsz = W*H*3
while True:
    buf = rd.stdout.read(fsz)
    if len(buf) < fsz: break
    x = torch.from_numpy(np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy())
    x = x.permute(2,0,1).unsqueeze(0).float().div_(255)
    fgr, pha, *rec = net(x, *rec, downsample_ratio=DSR)
    a = (pha[0,0].clamp(0,1)*255).round().byte().numpy()
    wr.stdin.write(a.tobytes())
    if wf:
        f8 = (fgr[0].clamp(0,1)*255).round().byte().permute(1,2,0).numpy()
        wf.stdin.write(f8.tobytes())
    n += 1
    if n % 50 == 0:
        print(f'  {n} frames  {(time.time()-t0)/n:.2f}s/frame  eta {(623-n)*(time.time()-t0)/n/60:.1f} min',
              file=sys.stderr, flush=True)
    if LIMIT and n >= LIMIT: break
wr.stdin.close(); wr.wait()
if wf: wf.stdin.close(); wf.wait()
rd.kill()
print(f'done: {n} frames in {time.time()-t0:.1f}s ({(time.time()-t0)/max(n,1):.2f}s/frame)', file=sys.stderr)
