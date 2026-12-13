import json, sys, time, urllib.request, uuid, os
HOST = "http://127.0.0.1:8188"
OUT = sys.argv[1]
POS = ("interior of a grand neoclassical villa hall, tall fluted stone columns, "
       "carved corinthian capitals, ornate cornice moulding and wall panelling, "
       "warm cream limestone and beige plaster, soft golden afternoon light entering "
       "from the left, gentle soft shadows falling to the right, shallow depth of field, "
       "defocused background, cinematic architectural photography, 85mm, elegant, "
       "muted warm palette, serene, no furniture")
NEG = ("people, person, man, woman, face, hands, text, letters, watermark, signature, "
       "harsh contrast, cold blue light, night, neon, cluttered, furniture, chairs, "
       "low quality, jpeg artifacts, distorted architecture, warped columns, "
       "duplicated structure, fisheye, tilted horizon, oversaturated")

def workflow(seed):
    return {
      "1": {"class_type":"CheckpointLoaderSimple","inputs":{"ckpt_name":"sd15.safetensors"}},
      "2": {"class_type":"CLIPTextEncode","inputs":{"text":POS,"clip":["1",1]}},
      "3": {"class_type":"CLIPTextEncode","inputs":{"text":NEG,"clip":["1",1]}},
      "4": {"class_type":"EmptyLatentImage","inputs":{"width":512,"height":896,"batch_size":1}},
      "5": {"class_type":"KSampler","inputs":{"seed":seed,"steps":26,"cfg":7.0,
            "sampler_name":"dpmpp_2m","scheduler":"karras","denoise":1.0,
            "model":["1",0],"positive":["2",0],"negative":["3",0],"latent_image":["4",0]}},
      "6": {"class_type":"VAEDecode","inputs":{"samples":["5",0],"vae":["1",2]}},
      "7": {"class_type":"SaveImage","inputs":{"filename_prefix":f"bg_{seed}","images":["6",0]}},
    }

def post(wf, cid):
    d = json.dumps({"prompt": wf, "client_id": cid}).encode()
    r = urllib.request.Request(HOST+"/prompt", d, {"Content-Type":"application/json"})
    return json.load(urllib.request.urlopen(r, timeout=60))["prompt_id"]

cid = str(uuid.uuid4())
seeds = [7731, 20461, 48802, 61137]
pids = {}
for s in seeds:
    pids[s] = post(workflow(s), cid)
    print("queued seed", s, pids[s], flush=True)

t0=time.time()
left = dict(pids)
while left and time.time()-t0 < 3000:
    time.sleep(10)
    for s, pid in list(left.items()):
        h = json.load(urllib.request.urlopen(HOST+f"/history/{pid}", timeout=30))
        if pid in h:
            for node in h[pid]["outputs"].values():
                for im in node.get("images", []):
                    u = f"{HOST}/view?filename={im['filename']}&subfolder={im.get('subfolder','')}&type={im['type']}"
                    p = os.path.join(OUT, f"bg_{s}.png")
                    open(p,"wb").write(urllib.request.urlopen(u, timeout=120).read())
                    print(f"  saved {p}  ({time.time()-t0:.0f}s)", flush=True)
            del left[s]
print("remaining:", list(left))
