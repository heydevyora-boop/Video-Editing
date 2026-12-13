import sys, json, numpy as np, torch
from PIL import Image
from sam2.build_sam import build_sam2
from sam2.sam2_image_predictor import SAM2ImagePredictor
torch.set_num_threads(4); torch.set_grad_enabled(False)
G, CKPT, CAM, OUT = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
keys = [int(x) for x in sys.argv[5].split(",")]
cam = {r["n"]: r for r in json.load(open(CAM))["frames"]}
ANCHOR = json.load(open(CAM))["anchor"]
groups = {
 "chair":  ([[175,1215],[905,1300],[140,1180],[870,1430],[560,1620]], [1,1,1,1,1]),
 "table":  ([[230,1715],[95,1850],[430,1700]],                        [1,1,1]),
 "corbel": ([[350,1500],[300,1420],[400,1600]],                       [1,1,1]),
}
m = build_sam2("configs/sam2.1/sam2.1_hiera_b+.yaml", CKPT, device="cpu")
p = SAM2ImagePredictor(m)
union = None
for n in keys:
    img = np.array(Image.open(f"{G}/insp/k{n}.png").convert("RGB"))
    p.set_image(img)
    dx, dy = cam[n]["dx"], cam[n]["dy"]           # where anchor content sits in frame n
    per = np.zeros(img.shape[:2], bool)
    for name,(pts,lab) in groups.items():
        q = np.array(pts, np.float32) + np.array([dx, dy], np.float32)
        mk, sc, _ = p.predict(point_coords=q, point_labels=np.array(lab), multimask_output=True)
        i = int(np.argmax(sc)); per |= mk[i].astype(bool)
        print(f"  frame {n:3d} {name:7s} score={sc[i]:.3f} cov={mk[i].mean():.4f}", flush=True)
    # shift this frame's mask BACK into anchor coordinates before unioning
    back = np.roll(np.roll(per, int(round(-dy)), axis=0), int(round(-dx)), axis=1)
    union = back if union is None else (union | back)
    print(f"  frame {n:3d} union-so-far cov={union.mean():.4f}", flush=True)
np.savez_compressed(OUT, mask=np.packbits(union), h=union.shape[0], w=union.shape[1], anchor=ANCHOR)
print("saved", OUT)
