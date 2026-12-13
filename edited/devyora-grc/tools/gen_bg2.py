import json, sys, time, urllib.request, uuid, os, shutil
HOST = "http://127.0.0.1:8188"
OUT = sys.argv[1]
SEEDS = [int(x) for x in sys.argv[2].split(",")]
POS = ("interior of a luxurious neoclassical villa hall, tall fluted marble columns with "
       "ornate carved corinthian capitals, deep cornice moulding, coffered ceiling, "
       "panelled walls in warm cream and honey limestone, polished marble floor, "
       "large arched window on the left spilling bright warm daylight across the room, "
       "soft directional sunlight, glowing warm highlights, rich golden ambience, "
       "crisp architectural detail, high dynamic range, bright and airy, "
       "cinematic architectural photography, 50mm, shallow depth of field, elegant, "
       "no furniture, no people")
NEG = ("people, person, man, woman, face, hands, text, letters, watermark, signature, "
       "dark, gloomy, dim, murky, underexposed, flat lighting, washed out, hazy, "
       "cold blue light, night, neon, cluttered, furniture, chairs, "
       "low quality, blurry, jpeg artifacts, distorted architecture, warped columns, "
       "duplicated structure, fisheye, tilted horizon, oversaturated, grainy")

def workflow(seed):
    return {
      "1": {"class_type":"CheckpointLoaderSimple","inputs":{"ckpt_name":"sd15.safetensors"}},
      "2": {"class_type":"CLIPTextEncode","inputs":{"text":POS,"clip":["1",1]}},
      "3": {"class_type":"CLIPTextEncode","inputs":{"text":NEG,"clip":["1",1]}},
      "4": {"class_type":"EmptyLatentImage","inputs":{"width":512,"height":896,"batch_size":1}},
      "5": {"class_type":"KSampler","inputs":{"seed":seed,"steps":28,"cfg":7.5,
            "sampler_name":"dpmpp_2m","scheduler":"karras","denoise":1.0,
            "model":["1",0],"positive":["2",0],"negative":["3",0],"latent_image":["4",0]}},
      # hires fix: upscale in latent space and refine, which is what actually puts
      # detail into the columns instead of just making a soft image bigger.
      "6": {"class_type":"LatentUpscale","inputs":{"samples":["5",0],"upscale_method":"bislerp",
            "width":768,"height":1344,"crop":"disabled"}},
      "7": {"class_type":"KSampler","inputs":{"seed":seed+1,"steps":14,"cfg":7.0,
            "sampler_name":"dpmpp_2m","scheduler":"karras","denoise":0.45,
            "model":["1",0],"positive":["2",0],"negative":["3",0],"latent_image":["6",0]}},
      "8": {"class_type":"VAEDecode","inputs":{"samples":["7",0],"vae":["1",2]}},
      "9": {"class_type":"SaveImage","inputs":{"filename_prefix":f"bg2_{seed}","images":["8",0]}},
    }

def post(wf, cid):
    d = json.dumps({"prompt": wf, "client_id": cid}).encode()
    r = urllib.request.Request(HOST+"/prompt", d, {"Content-Type":"application/json"})
    return json.loads(urllib.request.urlopen(r).read())["prompt_id"]

cid = str(uuid.uuid4())
for seed in SEEDS:
    t0=time.time()
    pid = post(workflow(seed), cid)
    print(f"queued seed {seed} -> {pid}", flush=True)
    while True:
        time.sleep(10)
        h = json.loads(urllib.request.urlopen(HOST+f"/history/{pid}").read())
        if pid in h:
            imgs = h[pid]["outputs"]["9"]["images"]
            for im in imgs:
                src = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "..","..","comfy","ComfyUI","output",im["filename"])
                src = os.path.normpath(src)
                dst = os.path.join(OUT, im["filename"])
                shutil.copy(src, dst)
                print(f"  saved {dst}  ({time.time()-t0:.0f}s)", flush=True)
            break
print("done", flush=True)
