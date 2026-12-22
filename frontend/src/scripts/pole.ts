// O cilindro de barbearia da abertura, deitado e girando com a rolagem da página.
const VERTEX = `attribute vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }`;

const FRAGMENT = `
#extension GL_OES_standard_derivatives : enable
precision highp float;
uniform vec2 size;
uniform float turn;
uniform vec2 light;

const vec3 CREAM = vec3(.93, .925, .89);
const vec3 RED = vec3(.70, .035, .045);
const vec3 NAVY = vec3(.02, .10, .36);

float band(float x, float center, float half_, float soft) {
  return smoothstep(half_ + soft, half_, abs(x - center));
}

void main() {
  float r = size.y * .5;
  float y = (gl_FragCoord.y - r) / r;
  float x = (gl_FragCoord.x - size.x * .5) / r;
  float z = sqrt(max(0., 1. - y * y));

  // Tambor listrado dentro do vidro: a refração puxa as listras para a borda.
  float inner = clamp(y / .93, -1., 1.);
  float angle = asin(inner);
  float u = x * .62 + angle * .55 + turn;
  float f = fract(u * .5) * 4.;
  float w = fwidth(u * .5) * 4.;
  w = min(w, .5);
  float red = smoothstep(1. - w, 1. + w, f) * (1. - smoothstep(2. - w, 2. + w, f));
  float navy = smoothstep(3. - w, 3. + w, f) * (1. - smoothstep(4. - w * 2., 4., f));
  vec3 color = mix(mix(CREAM, RED, red), NAVY, navy);

  float nz = sqrt(max(0., 1. - inner * inner));
  float diffuse = .16 + .98 * max(0., inner * .58 + nz * .76);
  color *= diffuse;
  color *= mix(.35, 1., smoothstep(0., .34, nz));

  // Parede do vidro, visível só na beirada.
  float wall = smoothstep(.915, .945, abs(y));
  vec3 glass = mix(vec3(.42, .48, .5), vec3(.88, .92, .92), smoothstep(-1., 1., y));
  color = mix(color, glass * (.55 + .5 * z), wall * .85);

  // Reflexo de duas janelas compridas, com os caixilhos escurecendo o vão.
  float a = asin(clamp(y, -1., 1.)) + light.y * .10;
  float along = x + light.x * .8 + y * .06;
  float frames = smoothstep(.0, .05, abs(fract(along * .42) - .5) - .025);
  float key = band(a, .62, .105, .035) * mix(.12, 1., frames);
  float fill = band(a, -.74, .035, .06) * .32;
  float rim = pow(1. - z, 3.) * .28;
  color += vec3(1., .99, .97) * (key * .80 + fill + rim);
  color += vec3(1.) * band(a, .62, .02, .5) * .10;

  color = color / (1. + max(0., max(color.r, max(color.g, color.b)) - 1.) * .6);
  float edge = smoothstep(0., 2. / r, 1. - abs(y));
  color = pow(clamp(color, 0., 1.), vec3(1. / 1.9));
  gl_FragColor = vec4(color * edge, edge);
}`;

export function startPole(canvas: HTMLCanvasElement) {
  const gl = canvas.getContext("webgl", { antialias: false, premultipliedAlpha: true });
  if (!gl || !gl.getExtension("OES_standard_derivatives")) return; // fica o cilindro em CSS

  const program = gl.createProgram()!;
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    console.error(gl.getProgramInfoLog(program));
    return;
  }
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.bindAttribLocation(program, 0, "p");
  gl.vertexAttribPointer(gl.getAttribLocation(program, "p"), 2, gl.FLOAT, false, 0, 0);
  const size = gl.getUniformLocation(program, "size");
  const turn = gl.getUniformLocation(program, "turn");
  const light = gl.getUniformLocation(program, "light");

  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const target = { x: 0, y: 0 };
  const pointer = { x: 0, y: 0 };
  let angle = 0;
  let scroll = scrollY;
  let previous = 0;
  let frame = 0;

  const draw = (time: number) => {
    const delta = Math.min(50, time - previous);
    previous = time;
    angle -= delta * 0.00012 + (scrollY - scroll) * 0.0022;
    scroll = scrollY;
    pointer.x += (target.x - pointer.x) * 0.06;
    pointer.y += (target.y - pointer.y) * 0.06;
    gl.uniform2f(size, canvas.width, canvas.height);
    gl.uniform1f(turn, angle);
    gl.uniform2f(light, pointer.x, pointer.y);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    if (!still) frame = requestAnimationFrame(draw);
  };

  new ResizeObserver(() => {
    const ratio = Math.min(devicePixelRatio, 2);
    canvas.width = Math.round(canvas.clientWidth * ratio);
    canvas.height = Math.round(canvas.clientHeight * ratio);
    gl.viewport(0, 0, canvas.width, canvas.height);
    if (still) draw(0);
  }).observe(canvas);

  if (!still) {
    new IntersectionObserver(([entry]) => {
      cancelAnimationFrame(frame);
      if (entry.isIntersecting) frame = requestAnimationFrame(draw);
    }).observe(canvas);
    addEventListener("pointermove", (event) => {
      target.x = event.clientX / innerWidth - 0.5;
      target.y = event.clientY / innerHeight - 0.5;
    });
  }
  canvas.parentElement!.classList.remove("pole");
}
