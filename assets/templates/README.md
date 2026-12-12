# Templates

Reusable presets, organized by which skill consumes them:

```
assets/templates/
├── remotion/<preset-name>/   — composition structures (caption style, intro/outro, lower-thirds)
│                                saved by motion-design when a layout is generic enough to reuse
└── comfyui/<style>.json      — exported ComfyUI API workflows per visual style
                                 (cinematic, anime, paper-cut, blueprint, ...),
                                 saved by background-generation
```

Check here before building a composition or workflow from scratch for a style
the pipeline has already produced.
