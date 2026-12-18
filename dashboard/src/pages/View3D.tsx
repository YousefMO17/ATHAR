import { useEffect, useRef, useState } from "react";
import { get } from "../api";
import type { PageProps } from "../App";
import { Panel } from "../components/ui";

interface ScenePart { name: string; kind: string; colour: [number, number, number]; height_m: number; basis: string;
  note: string; positions: number[]; normals: number[]; indices: number[] }
interface Scene { map_id: string; name: string; source: string; mode: string; label: string; parts: ScenePart[] }
type Source = "plan" | "discovered";

const VERTEX = `attribute vec3 p; attribute vec3 n; uniform mat4 m; varying vec3 vn;
void main() { vn = n; gl_Position = m * vec4(p, 1.0); }`;
const FRAGMENT = `precision mediump float; uniform vec3 c; varying vec3 vn;
void main() { float l = 0.45 + 0.55 * max(dot(normalize(vn), normalize(vec3(0.4, 0.9, 0.3))), 0.0);
  gl_FragColor = vec4(c * l, 1.0); }`;

/** Column-major 4x4 helpers, enough for a perspective orbit camera. */
const mul = (a: number[], b: number[]) => {
  const o = new Array(16).fill(0);
  for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) for (let k = 0; k < 4; k++) o[j * 4 + i] += a[k * 4 + i] * b[j * 4 + k];
  return o;
};
const perspective = (fov: number, aspect: number, near: number, far: number) => {
  const f = 1 / Math.tan(fov / 2), r = 1 / (near - far);
  return [f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) * r, -1, 0, 0, 2 * far * near * r, 0];
};
const lookAt = (eye: number[], at: number[]) => {
  const z = norm(sub(eye, at)), x = norm(cross([0, 1, 0], z)), y = cross(z, x);
  return [x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, eye), -dot(y, eye), -dot(z, eye), 1];
};
const sub = (a: number[], b: number[]) => a.map((v, i) => v - b[i]);
const dot = (a: number[], b: number[]) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a: number[], b: number[]) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a: number[]) => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return a.map((v) => v / l); };

/** ATH-404: Mode A extrusion of the map, in a small WebGL viewer of ATHAR's own (no 3D library). */
export function View3D({ state }: PageProps) {
  const [source, setSource] = useState<Source>("plan");
  const [scene, setScene] = useState<Scene | null>(null);
  const [error, setError] = useState<string | null>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const camera = useRef({ yaw: 0.8, pitch: 0.9, distance: 0 });
  const mapId = state.environment?.map_id;

  useEffect(() => {
    setScene(null); setError(null);
    if (!mapId) return;
    get<Scene>(`/3d/${source}.json`).then((s) => (s ? setScene(s) : setError("not available")));
  }, [mapId, source]);

  useEffect(() => {
    const el = canvas.current;
    if (!el || !scene) return;
    const gl = el.getContext("webgl", { antialias: true });
    if (!gl) { setError("WebGL is not available in this browser"); return; }
    const shader = (type: number, src: string) => { const s = gl.createShader(type)!; gl.shaderSource(s, src); gl.compileShader(s); return s; };
    const prog = gl.createProgram()!;
    gl.attachShader(prog, shader(gl.VERTEX_SHADER, VERTEX)); gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, FRAGMENT));
    gl.linkProgram(prog); gl.useProgram(prog);
    gl.getExtension("OES_element_index_uint");
    const parts = scene.parts.map((p) => {
      const buf = (data: ArrayBufferView, target: number) => { const b = gl.createBuffer()!; gl.bindBuffer(target, b); gl.bufferData(target, data, gl.STATIC_DRAW); return b; };
      return { p: buf(new Float32Array(p.positions), gl.ARRAY_BUFFER), n: buf(new Float32Array(p.normals), gl.ARRAY_BUFFER),
        i: buf(new Uint32Array(p.indices), gl.ELEMENT_ARRAY_BUFFER), count: p.indices.length, colour: p.colour };
    });
    const all = scene.parts.flatMap((p) => p.positions);
    const xs = all.filter((_, i) => i % 3 === 0), zs = all.filter((_, i) => i % 3 === 2);
    const centre = [(Math.min(...xs) + Math.max(...xs)) / 2, 0.8, (Math.min(...zs) + Math.max(...zs)) / 2];
    const span = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...zs) - Math.min(...zs));
    if (!camera.current.distance) camera.current.distance = span * 0.9;
    const locP = gl.getAttribLocation(prog, "p"), locN = gl.getAttribLocation(prog, "n");
    const locM = gl.getUniformLocation(prog, "m"), locC = gl.getUniformLocation(prog, "c");
    let frame = 0;
    const draw = () => {
      const w = el.clientWidth, h = el.clientHeight;
      if (el.width !== w || el.height !== h) { el.width = w; el.height = h; }
      gl.viewport(0, 0, w, h); gl.clearColor(0.04, 0.07, 0.12, 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);
      const { yaw, pitch, distance } = camera.current;
      const eye = [centre[0] + distance * Math.cos(pitch) * Math.sin(yaw), centre[1] + distance * Math.sin(pitch),
        centre[2] + distance * Math.cos(pitch) * Math.cos(yaw)];
      gl.uniformMatrix4fv(locM, false, new Float32Array(mul(perspective(0.9, w / h, 0.05, span * 10), lookAt(eye, centre))));
      for (const part of parts) {
        gl.bindBuffer(gl.ARRAY_BUFFER, part.p); gl.enableVertexAttribArray(locP); gl.vertexAttribPointer(locP, 3, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, part.n); gl.enableVertexAttribArray(locN); gl.vertexAttribPointer(locN, 3, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, part.i); gl.uniform3fv(locC, part.colour);
        gl.drawElements(gl.TRIANGLES, part.count, gl.UNSIGNED_INT, 0);
      }
      frame = requestAnimationFrame(draw);
    };
    draw();
    let drag: { x: number; y: number } | null = null;
    const down = (e: PointerEvent) => { drag = { x: e.clientX, y: e.clientY }; };
    const move = (e: PointerEvent) => {
      if (!drag) return;
      camera.current.yaw -= (e.clientX - drag.x) * 0.01;
      camera.current.pitch = Math.min(1.5, Math.max(0.1, camera.current.pitch + (e.clientY - drag.y) * 0.01));
      drag = { x: e.clientX, y: e.clientY };
    };
    const up = () => { drag = null; };
    const wheel = (e: WheelEvent) => { e.preventDefault(); camera.current.distance = Math.min(span * 4, Math.max(1, camera.current.distance * (e.deltaY > 0 ? 1.1 : 0.9))); };
    el.addEventListener("pointerdown", down); window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
    el.addEventListener("wheel", wheel, { passive: false });
    return () => {
      cancelAnimationFrame(frame);
      el.removeEventListener("pointerdown", down); window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up); el.removeEventListener("wheel", wheel);
    };
  }, [scene]);

  if (!state.environment) {
    return <div className="page"><Panel title="3D view"><p className="empty">Insert a map in the Map Library first.</p></Panel></div>;
  }
  return (
    <div className="page view3d">
      <Panel title="3D view (Mode A: extrusion)" note={scene?.label ?? "Mode A extrudes the 2D map; Mode B (measured 3D) has no source yet."}
        actions={<>
          <button className={source === "plan" ? "on" : ""} onClick={() => setSource("plan")} data-testid="source-plan">Floor plan</button>
          <button className={source === "discovered" ? "on" : ""} onClick={() => setSource("discovered")} data-testid="source-discovered"
            disabled={!state.exploration}>Discovered by the robots</button>
          <a className="button" href={`/api/3d/${source}.glb`} download data-testid="export-glb">Export GLB</a>
        </>}>
        {error && <p className="error">{error}</p>}
        <canvas ref={canvas} className="viewer" data-testid="viewer3d" aria-label="3D view of the map; drag to orbit, wheel to zoom" />
        {scene && <table className="table" data-testid="heights">
          <thead><tr><th>Part</th><th>Height</th><th>Basis</th><th>Note</th></tr></thead>
          <tbody>{scene.parts.map((p) => <tr key={p.name}><td>{p.name}</td><td>{p.height_m} m</td><td><b>{p.basis}</b></td><td>{p.note}</td></tr>)}</tbody>
        </table>}
      </Panel>
    </div>
  );
}
