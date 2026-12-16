// A small WebGL2 ray-marching volume renderer. No libraries: one 3D texture, one full-screen shader.
import { EXTENT, type Dims } from './viewer'

export interface RenderParams {
  yaw: number // degrees
  pitch: number // degrees
  zoom: number
  cutaway: boolean
  cut: [number, number, number] // cut-away corner, 0..1 along x, y, z
}

const VERT = `#version 300 es
void main() {
  vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}`

// Model space: u = patient right->left, v = feet->head, w = posterior->anterior (the viewer looks along -w
// from the front when yaw = pitch = 0). Texture space: x = u, y = anterior->posterior, z = head->feet.
const FRAG = `#version 300 es
precision highp float;
precision highp sampler3D;
uniform sampler3D uVol;
uniform vec2 uRes;
uniform mat3 uInv;      // view space -> model space
uniform float uZoom;
uniform vec3 uHalf;     // half size of the box in model space
uniform vec3 uCut;
uniform float uCutOn;
out vec4 outColor;

vec3 toTex(vec3 p) {
  return vec3(p.x / (2.0 * uHalf.x) + 0.5, 0.5 - p.z / (2.0 * uHalf.z), 0.5 - p.y / (2.0 * uHalf.y));
}

float density(vec3 t) { return texture(uVol, t).r; }

float sigma(float d) {
  float s = smoothstep(0.28, 0.90, d);
  return 30.0 * s * s * s + 0.45 * smoothstep(0.14, 0.30, d);
}

void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * uRes) / min(uRes.x, uRes.y);
  vec2 s = uv * (1.55 / uZoom);
  vec3 ro = uInv * vec3(s, 3.0);
  vec3 rd = normalize(uInv * vec3(0.0, 0.0, -1.0));

  vec3 inv = 1.0 / rd;
  vec3 t0 = (-uHalf - ro) * inv;
  vec3 t1 = (uHalf - ro) * inv;
  vec3 tmin = min(t0, t1), tmax = max(t0, t1);
  float tn = max(max(tmin.x, tmin.y), tmin.z);
  float tf = min(min(tmax.x, tmax.y), tmax.z);
  if (tf <= tn) { outColor = vec4(0.0); return; }

  const int STEPS = 160;
  float dt = (tf - tn) / float(STEPS);
  vec3 light = normalize(uInv * vec3(-0.4, 0.6, 1.0));
  vec3 col = vec3(0.0);
  float alpha = 0.0;
  vec3 e = vec3(1.0 / 128.0);

  for (int i = 0; i < STEPS; i++) {
    vec3 p = ro + rd * (tn + dt * (float(i) + 0.5));
    vec3 t = toTex(p);
    if (uCutOn > 0.5 && t.x < uCut.x && t.y < uCut.y && t.z < uCut.z) continue;
    float d = density(t);
    float sg = sigma(d);
    if (sg < 0.02) continue;
    vec3 g = vec3(
      density(t + vec3(e.x, 0, 0)) - density(t - vec3(e.x, 0, 0)),
      density(t + vec3(0, e.y, 0)) - density(t - vec3(0, e.y, 0)),
      density(t + vec3(0, 0, e.z)) - density(t - vec3(0, 0, e.z)));
    // texture-space gradient -> model space (axes: x->u, y->-w, z->-v)
    vec3 n = vec3(g.x, -g.z, -g.y);
    float shade = 0.55;
    if (dot(n, n) > 1e-7) shade = 0.35 + 0.65 * abs(dot(normalize(n), light));
    vec3 base = mix(vec3(0.78, 0.42, 0.36), vec3(0.97, 0.94, 0.86), smoothstep(0.60, 0.88, d));
    float a = 1.0 - exp(-sg * dt * 3.2);
    col += (1.0 - alpha) * a * base * shade;
    alpha += (1.0 - alpha) * a;
    if (alpha > 0.97) break;
  }
  outColor = vec4(col, alpha);
}`

function rotationInverse(yawDeg: number, pitchDeg: number): number[] {
  // R = Rx(pitch) * Ry(yaw) maps model -> view; we need its inverse (transpose), column-major.
  const y = (yawDeg * Math.PI) / 180
  const p = (pitchDeg * Math.PI) / 180
  const cy = Math.cos(y), sy = Math.sin(y), cp = Math.cos(p), sp = Math.sin(p)
  const ry = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]
  const rx = [[1, 0, 0], [0, cp, -sp], [0, sp, cp]]
  const r = [0, 1, 2].map((i) => [0, 1, 2].map((j) => rx[i][0] * ry[0][j] + rx[i][1] * ry[1][j] + rx[i][2] * ry[2][j]))
  // transpose, then flatten column-major (column j of R^T = row j of R)
  return [r[0][0], r[0][1], r[0][2], r[1][0], r[1][1], r[1][2], r[2][0], r[2][1], r[2][2]]
}

export class VolumeRenderer {
  private gl: WebGL2RenderingContext
  private program: WebGLProgram
  private texture: WebGLTexture
  private u: Record<string, WebGLUniformLocation | null> = {}
  private canvas: HTMLCanvasElement

  constructor(canvas: HTMLCanvasElement, dims: Dims, voxels: Uint8Array) {
    this.canvas = canvas
    const gl = canvas.getContext('webgl2', { premultipliedAlpha: true, antialias: false, alpha: true })
    if (!gl) throw new Error('WebGL2 is not available in this browser')
    this.gl = gl
    this.program = this.link(VERT, FRAG)
    for (const name of ['uVol', 'uRes', 'uInv', 'uZoom', 'uHalf', 'uCut', 'uCutOn']) {
      this.u[name] = gl.getUniformLocation(this.program, name)
    }
    const tex = gl.createTexture()
    if (!tex) throw new Error('Could not create a 3D texture')
    this.texture = tex
    gl.bindTexture(gl.TEXTURE_3D, tex)
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1)
    gl.texImage3D(gl.TEXTURE_3D, 0, gl.R8, dims.width, dims.height, dims.depth, 0, gl.RED, gl.UNSIGNED_BYTE, voxels)
    gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MIN_FILTER, gl.LINEAR)
    gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MAG_FILTER, gl.LINEAR)
    for (const w of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T, gl.TEXTURE_WRAP_R]) {
      gl.texParameteri(gl.TEXTURE_3D, w, gl.CLAMP_TO_EDGE)
    }
  }

  private link(vs: string, fs: string): WebGLProgram {
    const gl = this.gl
    const compile = (type: number, src: string) => {
      const sh = gl.createShader(type)!
      gl.shaderSource(sh, src)
      gl.compileShader(sh)
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(sh) ?? 'shader error')
      return sh
    }
    const prog = gl.createProgram()!
    gl.attachShader(prog, compile(gl.VERTEX_SHADER, vs))
    gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, fs))
    gl.linkProgram(prog)
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog) ?? 'link error')
    return prog
  }

  /** Match the drawing buffer to the element's on-screen size. */
  resize(): void {
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    const w = Math.max(1, Math.round(this.canvas.clientWidth * dpr))
    const h = Math.max(1, Math.round(this.canvas.clientHeight * dpr))
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w
      this.canvas.height = h
    }
  }

  render(p: RenderParams): void {
    const gl = this.gl
    this.resize()
    gl.viewport(0, 0, this.canvas.width, this.canvas.height)
    gl.clearColor(0, 0, 0, 0)
    gl.clear(gl.COLOR_BUFFER_BIT)
    gl.useProgram(this.program)
    gl.activeTexture(gl.TEXTURE0)
    gl.bindTexture(gl.TEXTURE_3D, this.texture)
    gl.uniform1i(this.u.uVol, 0)
    gl.uniform2f(this.u.uRes, this.canvas.width, this.canvas.height)
    gl.uniformMatrix3fv(this.u.uInv, false, rotationInverse(p.yaw, p.pitch))
    gl.uniform1f(this.u.uZoom, p.zoom)
    gl.uniform3f(this.u.uHalf, EXTENT.x / 2, EXTENT.z / 2, EXTENT.y / 2)
    gl.uniform3f(this.u.uCut, ...p.cut)
    gl.uniform1f(this.u.uCutOn, p.cutaway ? 1 : 0)
    gl.drawArrays(gl.TRIANGLES, 0, 3)
  }

  dispose(): void {
    this.gl.deleteTexture(this.texture)
    this.gl.deleteProgram(this.program)
  }
}

/** True if this browser can run the 3D renderer. Releases the probe context straight away. */
export function webgl2Supported(): boolean {
  try {
    const gl = document.createElement('canvas').getContext('webgl2')
    gl?.getExtension('WEBGL_lose_context')?.loseContext()
    return !!gl
  } catch {
    return false
  }
}
