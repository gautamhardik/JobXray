"use client";

// The page's 3D scene: an offer letter lying on a light table. A beam sweeps it and the pointer
// works as a lens: where either passes, the paper turns into X-ray film and the requests for
// money, codes and hurry light up. Further down the page the whole letter turns to film and its
// layers lift off it: the plain text, then the requests.
// three.js loads after the page is usable; without WebGL, or with reduced motion, the page
// keeps a still picture or a plain gradient.

import { useEffect, useRef, useState } from "react";

import { drawLetter, HEIGHT, WIDTH } from "./letter";

export type Phase = "input" | "running" | "result";
export type Tone = "scan" | "stop" | "verify" | "proceed";

// The highlighter while scanning; the answer's own ink once there is one.
const TONES: Record<Tone, string> = { scan: "#ece43a", stop: "#cf3a25", verify: "#c08318", proceed: "#22804f" };
const INK = 0x111614;

const LETTER_VERTEX = `
  uniform float uTime;
  varying vec2 vUv;
  varying float vBend;
  void main() {
    vUv = uv;
    vec3 p = position;
    float bend = sin(uv.y * 3.1 + uTime * 0.7) * 0.035 + sin(uv.x * 2.3 + uTime * 0.5) * 0.02;
    p.z += bend;
    vBend = bend;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
  }`;

const LETTER_FRAGMENT = `
  uniform sampler2D uPaper;
  uniform sampler2D uFilm;
  uniform vec2 uPointer;
  uniform float uLens;
  uniform float uBeam;
  uniform float uBeamOn;
  uniform float uReveal;
  uniform float uTime;
  uniform float uOpacity;
  uniform vec3 uTint;
  varying vec2 vUv;
  varying float vBend;

  float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
  float noise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
  }

  void main() {
    vec2 aspect = vec2(1.0, ${(HEIGHT / WIDTH).toFixed(4)});
    float wobble = (noise(vUv * 7.0 + uTime * 0.5) - 0.5) * 0.022;
    float lens = (1.0 - smoothstep(0.17, 0.2, distance(vUv * aspect, uPointer * aspect) + wobble)) * uLens;
    float band = (1.0 - smoothstep(0.045, 0.075, abs(vUv.y - uBeam) + wobble)) * uBeamOn;
    float local = max(lens, band); // the highlighter edge belongs to the lens and the bar, not to the whole sheet turning
    float seen = clamp(max(local, uReveal), 0.0, 1.0);

    vec3 paper = texture2D(uPaper, vUv).rgb * (0.9 + vBend * 2.2);
    vec3 film = texture2D(uFilm, vUv).rgb;
    film += film * 0.18 * sin(vUv.y * 700.0 + uTime * 6.0);

    vec3 colour = mix(paper, film, seen);
    float rim = smoothstep(0.02, 0.5, local) * (1.0 - smoothstep(0.5, 0.98, local)) * (1.0 - uReveal);
    colour = mix(colour, uTint, min(1.0, rim * 1.4));
    float edge = smoothstep(0.0, 0.012, vUv.x) * smoothstep(0.0, 0.012, 1.0 - vUv.x) * smoothstep(0.0, 0.009, vUv.y) * smoothstep(0.0, 0.009, 1.0 - vUv.y);
    colour = mix(vec3(0.1, 0.09, 0.08), colour, edge);
    gl_FragColor = vec4(colour, uOpacity);
    #include <colorspace_fragment>
  }`;

const GLOW_VERTEX = `varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`;
const BEAM_FRAGMENT = `
  uniform vec3 uTint; uniform float uOpacity; varying vec2 vUv;
  void main() {
    float core = 1.0 - smoothstep(0.0, 0.035, abs(vUv.y - 0.5));
    float halo = pow(1.0 - abs(vUv.y - 0.5) * 2.0, 3.0) * 0.35;
    float ends = smoothstep(0.0, 0.12, vUv.x) * smoothstep(0.0, 0.12, 1.0 - vUv.x);
    gl_FragColor = vec4(mix(uTint, vec3(0.1, 0.09, 0.08), core), min(1.0, core + halo * 1.5) * ends * uOpacity);
    #include <colorspace_fragment>
  }`;

const DUST_VERTEX = `
  uniform float uTime; uniform float uSpeed; uniform float uPixel;
  attribute float aSeed;
  varying float vFade;
  void main() {
    vec3 p = position;
    p.y = mod(p.y + uTime * uSpeed * (0.15 + aSeed * 0.35) + 6.0, 12.0) - 6.0;
    p.x += sin(uTime * 0.3 + aSeed * 40.0) * 0.25;
    vec4 view = modelViewMatrix * vec4(p, 1.0);
    gl_Position = projectionMatrix * view;
    gl_PointSize = uPixel * (7.0 + aSeed * 16.0) / -view.z;
    vFade = smoothstep(-16.0, -3.0, view.z) * (0.35 + 0.65 * sin(uTime * (0.6 + aSeed) + aSeed * 90.0) * 0.5 + 0.3);
  }`;
const DUST_FRAGMENT = `
  varying float vFade;
  void main() {
    float d = length(gl_PointCoord - 0.5);
    gl_FragColor = vec4(vec3(0.1, 0.09, 0.08), (1.0 - smoothstep(0.1, 0.5, d)) * vFade * 0.3);
  }`;

type Pose = { x: number; y: number; z: number; turn: number; tilt: number; scale: number; apart: number; opacity: number; reveal: number; beam: number; speed: number };

const mix = (a: number, b: number, t: number) => a + (b - a) * t;
const ease = (t: number) => t * t * (3 - 2 * t);
const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

/** Where the letter should be for this phase, screen shape and scroll position (in screen heights). */
function poseFor(phase: Phase, wide: boolean, side: number, fit: number, passed: number, opening: number, leaving: number): Pose {
  const halfWidth = side / 0.52;
  if (phase === "running")
    return wide
      ? { x: side, y: 0, z: 0, turn: -0.28, tilt: 0.04, scale: fit, apart: 0.55, opacity: 1, reveal: 0, beam: 1, speed: 3.2 }
      : { x: 0, y: 0.3, z: -1.5, turn: -0.15, tilt: 0.05, scale: 1, apart: 0, opacity: 0.2, reveal: 0, beam: 1, speed: 3.2 };
  if (phase === "result")
    return wide
      ? { x: side * 1.05, y: 0.1, z: -0.6, turn: -0.5, tilt: 0.06, scale: fit, apart: 0.3, opacity: 1, reveal: 1, beam: 0, speed: 0.6 }
      : { x: 0, y: 0.4, z: -3, turn: -0.3, tilt: 0.05, scale: 1, apart: 0, opacity: 0.1, reveal: 0, beam: 0, speed: 0.6 };
  const start: Pose = wide
    ? { x: side, y: -0.05, z: 0, turn: -0.38, tilt: 0.07, scale: fit, apart: 0, opacity: 1, reveal: 0, beam: 1, speed: 1 }
    : { x: 0, y: 0.9, z: -2.2, turn: -0.22, tilt: 0.1, scale: 1, apart: 0, opacity: 0.22, reveal: 0, beam: 1, speed: 1 }; // behind the words: faint paper, never dark film
  const opened: Pose = wide
    ? { ...start, x: -halfWidth * 0.5, y: 0, turn: 0.62, tilt: 0.02, apart: 1, reveal: 1, scale: Math.min(1, fit * 1.15) * 0.9 }
    : { ...start, y: 0.2, turn: 0.5, opacity: 0.16 };
  const away: Pose = { ...opened, x: 0, y: 0.2, z: -4.5, turn: 0.2, apart: 0, opacity: wide ? 0.2 : 0.1, reveal: 0, beam: 0 }; // paper again: the sections after this are text
  // Between the first screen and the steps the letter steps back, so the cards in between have the room.
  const waiting: Pose = { ...start, y: 0.5, z: -3.4, opacity: wide ? 0.26 : 0.12, turn: -0.7 };
  const [from, to, t] = leaving > 0 ? [opened, away, ease(leaving)] : opening > 0 ? [waiting, opened, ease(opening)] : [start, waiting, ease(passed)];
  const out = {} as Pose;
  for (const key of Object.keys(from) as (keyof Pose)[]) out[key] = mix(from[key], to[key], t);
  return out;
}

export default function Scene({ phase, tone }: { phase: Phase; tone: Tone }) {
  const host = useRef<HTMLDivElement>(null);
  const live = useRef({ phase, tone });
  live.current = { phase, tone };
  const [state, setState] = useState<"loading" | "on" | "off">("loading");

  useEffect(() => {
    const element = host.current;
    if (!element) return;
    let stop = () => {};
    let cancelled = false;

    import("three")
      .then((THREE) => {
        if (cancelled) return;
        let renderer: import("three").WebGLRenderer;
        try {
          renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
        } catch {
          setState("off");
          return;
        }
        const still = window.matchMedia("(prefers-reduced-motion: reduce)");
        renderer.setClearColor(0x000000, 0);
        element.appendChild(renderer.domElement);

        const scene = new THREE.Scene();
        const camera = new THREE.PerspectiveCamera(34, 1, 0.1, 60);
        camera.position.set(0, 0, 8);
        const halfHeight = Math.tan((camera.fov * Math.PI) / 360) * camera.position.z;

        const texture = (layer: Parameters<typeof drawLetter>[0]) => {
          const made = new THREE.CanvasTexture(drawLetter(layer));
          made.colorSpace = THREE.SRGBColorSpace;
          made.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
          return made;
        };
        const textures = { paper: texture("paper"), film: texture("film"), lines: texture("lines"), flags: texture("flags") };
        const tint = new THREE.Color(TONES.scan);
        const tintUniform = { value: tint };

        const H = 3.5;
        const W = (H * WIDTH) / HEIGHT;
        const letter = new THREE.Group();
        scene.add(letter);

        const page = new THREE.ShaderMaterial({
          vertexShader: LETTER_VERTEX,
          fragmentShader: LETTER_FRAGMENT,
          transparent: true,
          side: THREE.DoubleSide,
          uniforms: {
            uPaper: { value: textures.paper },
            uFilm: { value: textures.film },
            uPointer: { value: new THREE.Vector2(-2, -2) },
            uLens: { value: 0 },
            uBeam: { value: 0.5 },
            uBeamOn: { value: 1 },
            uReveal: { value: 0 },
            uTime: { value: 0 },
            uOpacity: { value: 0 },
            uTint: tintUniform,
          },
        });
        const sheet = new THREE.Mesh(new THREE.PlaneGeometry(W, H, 24, 32), page);
        sheet.renderOrder = 3;
        letter.add(sheet);

        // The letter's shadow on the table.
        const shadowMaterial = new THREE.ShaderMaterial({
          vertexShader: GLOW_VERTEX,
          fragmentShader: `uniform float uOpacity; varying vec2 vUv; void main() { vec2 q = abs(vUv - 0.5) * 2.0; float d = max(q.x, q.y); gl_FragColor = vec4(vec3(0.07, 0.06, 0.05), (1.0 - smoothstep(0.55, 1.0, d)) * 0.34 * uOpacity); }`,
          transparent: true,
          depthWrite: false,
          uniforms: { uOpacity: { value: 0 } },
        });
        const shadow = new THREE.Mesh(new THREE.PlaneGeometry(W * 1.5, H * 1.4), shadowMaterial);
        shadow.position.set(0.2, -0.26, -0.3);
        shadow.renderOrder = 0;
        letter.add(shadow);

        const layerOf = (map: import("three").Texture, order: number) => {
          const material = new THREE.MeshBasicMaterial({ map, transparent: true, opacity: 0, depthWrite: false, side: THREE.DoubleSide });
          const mesh = new THREE.Mesh(new THREE.PlaneGeometry(W, H), material);
          mesh.renderOrder = order;
          letter.add(mesh);
          return mesh;
        };
        const lines = layerOf(textures.lines, 4);
        const flags = layerOf(textures.flags, 5);

        const beamMaterial = new THREE.ShaderMaterial({
          vertexShader: GLOW_VERTEX,
          fragmentShader: BEAM_FRAGMENT,
          transparent: true,
          depthWrite: false,
          depthTest: false,
          uniforms: { uTint: tintUniform, uOpacity: { value: 1 } },
        });
        const beam = new THREE.Mesh(new THREE.PlaneGeometry(W * 1.5, 0.9), beamMaterial);
        beam.renderOrder = 6;
        letter.add(beam);

        // Viewfinder corners around the letter.
        const corner = 0.32;
        const fx = W / 2 + 0.22;
        const fy = H / 2 + 0.22;
        const points: number[] = [];
        for (const sx of [-1, 1])
          for (const sy of [-1, 1]) points.push(sx * fx, sy * fy, 0, sx * (fx - corner), sy * fy, 0, sx * fx, sy * fy, 0, sx * fx, sy * (fy - corner), 0);
        const frameGeometry = new THREE.BufferGeometry();
        frameGeometry.setAttribute("position", new THREE.Float32BufferAttribute(points, 3));
        const frameMaterial = new THREE.LineBasicMaterial({ color: INK, transparent: true, opacity: 0 });
        const frame = new THREE.LineSegments(frameGeometry, frameMaterial);
        letter.add(frame);

        const COUNT = window.innerWidth < 700 ? 220 : 520; // paper dust in the light of the table
        const positions = new Float32Array(COUNT * 3);
        const seeds = new Float32Array(COUNT);
        for (let i = 0; i < COUNT; i++) {
          positions[i * 3] = (Math.random() - 0.5) * 22;
          positions[i * 3 + 1] = (Math.random() - 0.5) * 12;
          positions[i * 3 + 2] = -Math.random() * 14 + 3;
          seeds[i] = Math.random();
        }
        const dustGeometry = new THREE.BufferGeometry();
        dustGeometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
        dustGeometry.setAttribute("aSeed", new THREE.BufferAttribute(seeds, 1));
        const dustMaterial = new THREE.ShaderMaterial({
          vertexShader: DUST_VERTEX,
          fragmentShader: DUST_FRAGMENT,
          transparent: true,
          depthWrite: false,
          uniforms: { uTime: { value: 0 }, uSpeed: { value: 1 }, uPixel: { value: 1 } },
        });
        const dust = new THREE.Points(dustGeometry, dustMaterial);
        dust.frustumCulled = false;
        scene.add(dust);

        let aspect = 1;
        function resize() {
          const width = element!.clientWidth || 1;
          const height = element!.clientHeight || 1;
          const ratio = Math.min(window.devicePixelRatio || 1, 1.75);
          renderer.setPixelRatio(ratio);
          renderer.setSize(width, height, false);
          aspect = width / height;
          camera.aspect = aspect;
          camera.updateProjectionMatrix();
          dustMaterial.uniforms.uPixel.value = ratio * (height / 900);
        }
        resize();
        const observer = new ResizeObserver(() => {
          resize();
          if (still.matches) draw(performance.now());
        });
        observer.observe(element);

        const pointer = new THREE.Vector2(0, 0);
        let pointerSeen = false;
        const onPointer = (event: PointerEvent) => {
          pointer.set((event.clientX / window.innerWidth) * 2 - 1, -(event.clientY / window.innerHeight) * 2 + 1);
          pointerSeen = event.pointerType !== "touch";
        };
        window.addEventListener("pointermove", onPointer, { passive: true });

        const ray = new THREE.Raycaster();
        const now: Pose = poseFor("input", true, halfHeight, 1, 0, 0, 0);
        // Where the letter has room: the part of the window to the right of the column of text.
        function room(): { wide: boolean; side: number; fit: number } {
          const width = element!.clientWidth || 1;
          const column = document.querySelector(".stage")?.getBoundingClientRect();
          const left = (column ? column.right : width * 0.6) + 28;
          const free = width - 20 - left;
          const unit = (2 * halfHeight * aspect) / width; // one CSS pixel in the scene's units, at the letter's distance
          return { wide: free >= 300 && aspect > 1.05, side: ((left + free / 2) / width - 0.5) * 2 * halfHeight * aspect, fit: Math.min(1, Math.max(0.5, (free * unit * 0.78) / (W * 0.93))) };
        }
        let place = room();
        let placed = 0;
        // The letter comes apart while the section that explains the steps is on screen.
        let section: Element | null = null;
        let looked = 0;
        function story(time: number): [number, number, number] {
          if (time - looked > 1000 || (section && !section.isConnected)) {
            section = document.querySelector(".how");
            looked = time;
          }
          const height = window.innerHeight || 1;
          const passed = clamp01((window.scrollY - height * 0.25) / (height * 0.6));
          if (!section) return [passed, 0, 0];
          const box = section.getBoundingClientRect();
          return [passed, clamp01((height * 0.9 - box.top) / (height * 0.6)), clamp01((height * 0.3 - box.bottom) / (height * 0.6))];
        }
        now.opacity = 0;
        const sway = { x: 0, y: 0 };
        const target = new THREE.Color();
        let last = performance.now();
        let clock = 0;
        let sweep = 0;

        function draw(time: number) {
          const dt = Math.min(0.25, (time - last) / 1000); // a slow frame still moves things the right distance
          last = time;
          const { phase: at, tone: mood } = live.current;
          if (time - placed > 400) {
            place = room();
            placed = time;
          }
          const goal = poseFor(at, place.wide, place.side, place.fit, ...story(time));
          const k = still.matches ? 1 : 1 - Math.exp(-dt * 3.2);
          for (const key of Object.keys(goal) as (keyof Pose)[]) now[key] = mix(now[key], goal[key], k);
          clock += dt * (still.matches ? 0 : 1);
          sweep += dt * (at === "running" ? 1.9 : 0.55) * (still.matches ? 0 : 1);

          sway.x = mix(sway.x, pointerSeen ? pointer.x : 0, k * 0.6);
          sway.y = mix(sway.y, pointerSeen ? pointer.y : 0, k * 0.6);
          letter.position.set(now.x, now.y + Math.sin(clock * 0.8) * 0.06, now.z);
          letter.rotation.set(now.tilt - sway.y * 0.08, now.turn + sway.x * 0.12, Math.sin(clock * 0.5) * 0.015);
          letter.scale.setScalar(now.scale * Math.min(1, aspect > 1 ? 1 : 0.85));
          camera.position.x = sway.x * 0.18;
          camera.position.y = sway.y * 0.12;
          camera.lookAt(0, 0, 0);

          lines.position.z = now.apart * 0.55;
          flags.position.z = now.apart * 1.1;
          (lines.material as import("three").MeshBasicMaterial).opacity = now.apart * 0.8 * now.opacity;
          (flags.material as import("three").MeshBasicMaterial).opacity = now.apart * now.opacity;

          const beamAt = still.matches ? 0.62 : 0.5 + 0.47 * Math.sin(sweep);
          beam.position.set(0, (beamAt - 0.5) * H, 0.06);
          beamMaterial.uniforms.uOpacity.value = now.beam * now.opacity;
          shadowMaterial.uniforms.uOpacity.value = now.opacity;
          frameMaterial.opacity = (0.7 + 0.3 * Math.sin(clock * 2)) * now.opacity;
          frame.scale.setScalar(1 + 0.012 * Math.sin(clock * 2));

          letter.updateMatrixWorld();
          camera.updateMatrixWorld();
          ray.setFromCamera(pointer, camera);
          const hit = pointerSeen ? ray.intersectObject(sheet)[0] : undefined;
          const uniforms = page.uniforms;
          if (hit?.uv) uniforms.uPointer.value.copy(hit.uv);
          uniforms.uLens.value = mix(uniforms.uLens.value, hit ? 1 : 0, k * 1.5 > 1 ? 1 : k * 1.5);
          uniforms.uBeam.value = beamAt;
          uniforms.uBeamOn.value = now.beam;
          uniforms.uReveal.value = now.reveal;
          uniforms.uTime.value = clock;
          uniforms.uOpacity.value = now.opacity;

          tint.lerp(target.set(TONES[at === "result" ? mood : "scan"]), k);
          dustMaterial.uniforms.uTime.value = clock;
          dustMaterial.uniforms.uSpeed.value = now.speed;
          renderer.render(scene, camera);
        }

        let frameId = 0;
        const loop = (time: number) => {
          draw(time);
          frameId = requestAnimationFrame(loop);
        };
        // With reduced motion nothing loops: the picture is redrawn only when something changes.
        const redraw = () => draw(performance.now());
        function run() {
          cancelAnimationFrame(frameId);
          window.removeEventListener("scroll", redraw);
          window.removeEventListener("pointermove", redraw);
          if (document.hidden) return;
          last = performance.now();
          if (still.matches) {
            redraw();
            window.addEventListener("scroll", redraw, { passive: true });
          } else frameId = requestAnimationFrame(loop);
        }
        run();
        document.addEventListener("visibilitychange", run);
        still.addEventListener("change", run);
        const lost = (event: Event) => {
          event.preventDefault();
          setState("off");
        };
        renderer.domElement.addEventListener("webglcontextlost", lost);
        element.addEventListener("scene:redraw", redraw);
        setState("on");

        stop = () => {
          cancelAnimationFrame(frameId);
          observer.disconnect();
          window.removeEventListener("pointermove", onPointer);
          window.removeEventListener("scroll", redraw);
          document.removeEventListener("visibilitychange", run);
          still.removeEventListener("change", run);
          element.removeEventListener("scene:redraw", redraw);
          renderer.domElement.removeEventListener("webglcontextlost", lost);
          for (const made of Object.values(textures)) made.dispose();
          for (const mesh of [sheet, lines, flags, beam, shadow]) {
            mesh.geometry.dispose();
            (mesh.material as import("three").Material).dispose();
          }
          frameGeometry.dispose();
          frameMaterial.dispose();
          dustGeometry.dispose();
          dustMaterial.dispose();
          renderer.dispose();
          renderer.domElement.remove();
        };
        if (cancelled) stop();
      })
      .catch(() => setState("off"));

    return () => {
      cancelled = true;
      stop();
    };
  }, []);

  // With reduced motion there is no loop, so a change of phase asks for one new picture.
  useEffect(() => {
    host.current?.dispatchEvent(new Event("scene:redraw"));
  }, [phase, tone]);

  return <div ref={host} className={`scene scene-${state}`} aria-hidden="true" />;
}
