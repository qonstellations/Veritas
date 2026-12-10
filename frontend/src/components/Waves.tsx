import { useEffect, useRef } from 'react'
import './Waves.css'

export interface WavesProps {
  backgroundColor?: string
  lineColor?: string
  accentColor?: string
  lightMode?: boolean
  opacity?: number
  lineStyle?: 'solid' | 'dashed'
  spacing?: number
  lineWidth?: number
  rotation?: number
  amplitude?: number
  scale?: number
  twist?: number
  speed?: number
  mouseInteraction?: boolean
  mouseRadius?: number
  mouseStrength?: number
  bounce?: number
  clickRipple?: boolean
  intro?: boolean
  fade?: number
  className?: string
}

const VERT_SRC = `#version 300 es
precision highp float;
in vec2 a_pos;
out vec2 v_uv;
void main() {
  v_uv = a_pos * 0.5 + 0.5;
  gl_Position = vec4(a_pos, 0.0, 1.0);
}
`

const FRAG_SRC = `#version 300 es
precision highp float;
in vec2 v_uv;
out vec4 fragColor;

uniform vec2 u_resolution;
uniform float u_time;
uniform vec3 u_lineColor;
uniform vec3 u_accentColor;
uniform float u_lightMode;
uniform float u_opacity;
uniform float u_lineStyle;
uniform float u_spacing;
uniform float u_lineWidth;
uniform float u_rotation;
uniform float u_amplitude;
uniform float u_scale;
uniform float u_twist;
uniform vec2 u_mouse;
uniform float u_mouseActive;
uniform float u_mouseRadius;
uniform float u_mouseStrength;
uniform float u_bounce;
uniform vec4 u_ripple;
uniform float u_fade;
uniform float u_intro;

vec2 hash22(vec2 p) {
  p = vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)));
  return -1.0 + 2.0 * fract(sin(p) * 43758.5453123);
}

float perlin(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  float a = dot(hash22(i + vec2(0.0, 0.0)), f - vec2(0.0, 0.0));
  float b = dot(hash22(i + vec2(1.0, 0.0)), f - vec2(1.0, 0.0));
  float c = dot(hash22(i + vec2(0.0, 1.0)), f - vec2(0.0, 1.0));
  float d = dot(hash22(i + vec2(1.0, 1.0)), f - vec2(1.0, 1.0));
  return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

void main() {
  vec2 p = v_uv * u_resolution;
  vec2 centered = p - 0.5 * u_resolution;

  float s = sin(u_rotation);
  float c = cos(u_rotation);
  float uAxis = centered.x * s - centered.y * c;
  float vAxis = centered.x * c + centered.y * s;

  float freq = 0.0028 / max(0.25, u_scale);
  float n1 = perlin(vec2(uAxis * freq + u_time * 0.34, vAxis * 0.0018 + u_time * 0.09));
  float n2 = perlin(vec2(uAxis * freq * 1.75 - u_time * 0.22, vAxis * 0.0026 + n1 * (1.0 + u_twist)));
  float waveDisp = (n1 * 0.65 + n2 * 0.35) * u_amplitude;
  waveDisp += sin(uAxis * freq * 2.1 + n1 * (1.2 + u_twist * 2.2)) * (u_amplitude * 0.24 * u_twist);

  float accentMix = 0.0;
  if (u_mouseActive > 0.001) {
    vec2 delta = p - u_mouse;
    float dist = length(delta);
    float rad = max(24.0, u_mouseRadius);
    float falloff = exp(-pow(dist / rad, 2.0)) * u_mouseActive;
    float push = (delta.y / max(28.0, dist)) + 0.35 * sin(u_time * (2.0 + u_bounce * 3.0));
    waveDisp += falloff * u_mouseStrength * 26.0 * push;
    accentMix = clamp(falloff * 0.95, 0.0, 1.0);
  }

  if (u_ripple.w > 0.001) {
    float rDist = length(p - u_ripple.xy);
    float ringRadius = u_ripple.z * 320.0;
    float ringEnv = exp(-pow((rDist - ringRadius) / 42.0, 2.0)) * exp(-u_ripple.z * (1.7 - 0.7 * u_bounce));
    waveDisp += sin((rDist - ringRadius) * 0.09) * ringEnv * 16.0 * u_ripple.w;
    accentMix = max(accentMix, clamp(ringEnv * u_ripple.w * 0.85, 0.0, 1.0));
  }

  float coord = vAxis + waveDisp;
  float sp = max(4.0, u_spacing);
  float distToLine = abs(fract(coord / sp + 0.5) - 0.5) * sp;
  float halfW = max(0.45, u_lineWidth * 0.5);
  float aa = max(0.8, fwidth(coord) * 0.75);
  float lineMask = 1.0 - smoothstep(max(0.0, halfW - aa * 0.35), halfW + aa, distToLine);

  if (u_lineStyle > 0.5) {
    float dashPhase = fract((uAxis + u_time * 18.0) / 16.0);
    lineMask *= smoothstep(0.05, 0.15, dashPhase) * (1.0 - smoothstep(0.65, 0.75, dashPhase));
  }

  float edgeFade = 1.0;
  if (u_fade > 0.001) {
    float m = clamp(u_fade * 0.42, 0.02, 0.48);
    float fx = smoothstep(0.0, m, v_uv.x) * smoothstep(1.0, 1.0 - m, v_uv.x);
    float fy = smoothstep(0.0, m, v_uv.y) * smoothstep(1.0, 1.0 - m, v_uv.y);
    edgeFade = fx * fy;
  }

  float modeBoost = u_lightMode > 0.5 ? 1.0 : 1.08;
  float alpha = clamp(lineMask * edgeFade * u_opacity * u_intro * modeBoost, 0.0, 1.0);
  vec3 color = mix(u_lineColor, u_accentColor, accentMix);
  fragColor = vec4(color * alpha, alpha);
}
`

function parseHexColor(hex: string, fallback: [number, number, number]): [number, number, number] {
  const clean = hex.trim().replace(/^#/, '')
  if (clean.length === 3) {
    const r = parseInt(clean[0] + clean[0], 16)
    const g = parseInt(clean[1] + clean[1], 16)
    const b = parseInt(clean[2] + clean[2], 16)
    if (!Number.isNaN(r) && !Number.isNaN(g) && !Number.isNaN(b)) {
      return [r / 255, g / 255, b / 255]
    }
  } else if (clean.length === 6) {
    const r = parseInt(clean.slice(0, 2), 16)
    const g = parseInt(clean.slice(2, 4), 16)
    const b = parseInt(clean.slice(4, 6), 16)
    if (!Number.isNaN(r) && !Number.isNaN(g) && !Number.isNaN(b)) {
      return [r / 255, g / 255, b / 255]
    }
  }
  return fallback
}

function compileShader(
  gl: WebGL2RenderingContext,
  type: number,
  source: string,
): WebGLShader | null {
  const shader = gl.createShader(type)
  if (!shader) return null
  gl.shaderSource(shader, source)
  gl.compileShader(shader)
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    gl.deleteShader(shader)
    return null
  }
  return shader
}

export function Waves({
  backgroundColor = 'transparent',
  lineColor = '#2E2E2E',
  accentColor = '#E4F222',
  lightMode = false,
  opacity = 0.4,
  lineStyle = 'solid',
  spacing = 16,
  lineWidth = 1,
  rotation = 90,
  amplitude = 22,
  scale = 1.45,
  twist = 0.65,
  speed = 0.45,
  mouseInteraction = true,
  mouseRadius = 165,
  mouseStrength = 0.65,
  bounce = 0.35,
  clickRipple = true,
  intro = true,
  fade = 0.62,
  className = '',
}: WavesProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const canvasRef = useRef<HTMLCanvasElement | null>(null)

  const propsRef = useRef({
    lineColor,
    accentColor,
    lightMode,
    opacity,
    lineStyle,
    spacing,
    lineWidth,
    rotation,
    amplitude,
    scale,
    twist,
    speed,
    mouseInteraction,
    mouseRadius,
    mouseStrength,
    bounce,
    clickRipple,
    intro,
    fade,
  })

  propsRef.current = {
    lineColor,
    accentColor,
    lightMode,
    opacity,
    lineStyle,
    spacing,
    lineWidth,
    rotation,
    amplitude,
    scale,
    twist,
    speed,
    mouseInteraction,
    mouseRadius,
    mouseStrength,
    bounce,
    clickRipple,
    intro,
    fade,
  }

  useEffect(() => {
    const container = containerRef.current
    const canvas = canvasRef.current
    if (!container || !canvas) return

    let gl: WebGL2RenderingContext | null = null
    try {
      gl = canvas.getContext('webgl2', {
        alpha: true,
        antialias: true,
        premultipliedAlpha: true,
        powerPreference: 'low-power',
      })
    } catch {
      gl = null
    }
    if (!gl) return

    const vShader = compileShader(gl, gl.VERTEX_SHADER, VERT_SRC)
    const fShader = compileShader(gl, gl.FRAGMENT_SHADER, FRAG_SRC)
    if (!vShader || !fShader) {
      if (vShader) gl.deleteShader(vShader)
      if (fShader) gl.deleteShader(fShader)
      return
    }

    const program = gl.createProgram()
    if (!program) {
      gl.deleteShader(vShader)
      gl.deleteShader(fShader)
      return
    }
    gl.attachShader(program, vShader)
    gl.attachShader(program, fShader)
    gl.linkProgram(program)
    gl.deleteShader(vShader)
    gl.deleteShader(fShader)

    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      gl.deleteProgram(program)
      return
    }

    const vao = gl.createVertexArray()
    const vbo = gl.createBuffer()
    gl.bindVertexArray(vao)
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo)
    gl.bufferData(
      gl.ARRAY_BUFFER,
      new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]),
      gl.STATIC_DRAW,
    )
    const posLoc = gl.getAttribLocation(program, 'a_pos')
    gl.enableVertexAttribArray(posLoc)
    gl.vertexAttribPointer(posLoc, 2, gl.FLOAT, false, 0, 0)
    gl.bindVertexArray(null)

    const uniforms = {
      resolution: gl.getUniformLocation(program, 'u_resolution'),
      time: gl.getUniformLocation(program, 'u_time'),
      lineColor: gl.getUniformLocation(program, 'u_lineColor'),
      accentColor: gl.getUniformLocation(program, 'u_accentColor'),
      lightMode: gl.getUniformLocation(program, 'u_lightMode'),
      opacity: gl.getUniformLocation(program, 'u_opacity'),
      lineStyle: gl.getUniformLocation(program, 'u_lineStyle'),
      spacing: gl.getUniformLocation(program, 'u_spacing'),
      lineWidth: gl.getUniformLocation(program, 'u_lineWidth'),
      rotation: gl.getUniformLocation(program, 'u_rotation'),
      amplitude: gl.getUniformLocation(program, 'u_amplitude'),
      scale: gl.getUniformLocation(program, 'u_scale'),
      twist: gl.getUniformLocation(program, 'u_twist'),
      mouse: gl.getUniformLocation(program, 'u_mouse'),
      mouseActive: gl.getUniformLocation(program, 'u_mouseActive'),
      mouseRadius: gl.getUniformLocation(program, 'u_mouseRadius'),
      mouseStrength: gl.getUniformLocation(program, 'u_mouseStrength'),
      bounce: gl.getUniformLocation(program, 'u_bounce'),
      ripple: gl.getUniformLocation(program, 'u_ripple'),
      fade: gl.getUniformLocation(program, 'u_fade'),
      intro: gl.getUniformLocation(program, 'u_intro'),
    }

    const reducedMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
    let prefersReduced = reducedMotionQuery.matches
    let isVisible = true
    let dpr = Math.min(window.devicePixelRatio || 1, 2)
    let widthPx = 1
    let heightPx = 1

    const pointer = {
      x: 0,
      y: 0,
      targetX: 0,
      targetY: 0,
      active: 0,
      targetActive: 0,
    }
    const ripple = {
      x: 0,
      y: 0,
      age: 0,
      active: 0,
    }

    const resize = () => {
      const rect = container.getBoundingClientRect()
      dpr = Math.min(window.devicePixelRatio || 1, 2)
      widthPx = Math.max(1, Math.floor(rect.width * dpr))
      heightPx = Math.max(1, Math.floor(rect.height * dpr))
      if (canvas.width !== widthPx || canvas.height !== heightPx) {
        canvas.width = widthPx
        canvas.height = heightPx
      }
      gl?.viewport(0, 0, widthPx, heightPx)
    }

    resize()

    const ro = new ResizeObserver(() => {
      resize()
      if (prefersReduced) renderFrame(0)
    })
    ro.observe(container)

    const onPointerMove = (evt: PointerEvent) => {
      if (!propsRef.current.mouseInteraction || prefersReduced) return
      const rect = container.getBoundingClientRect()
      if (
        evt.clientX >= rect.left &&
        evt.clientX <= rect.right &&
        evt.clientY >= rect.top &&
        evt.clientY <= rect.bottom
      ) {
        pointer.targetX = (evt.clientX - rect.left) * dpr
        pointer.targetY = (rect.bottom - evt.clientY) * dpr
        pointer.targetActive = 1
      } else {
        pointer.targetActive = 0
      }
    }

    const onPointerLeave = () => {
      pointer.targetActive = 0
    }

    const onClick = (evt: MouseEvent) => {
      if (!propsRef.current.clickRipple || prefersReduced) return
      const rect = container.getBoundingClientRect()
      if (
        evt.clientX >= rect.left &&
        evt.clientX <= rect.right &&
        evt.clientY >= rect.top &&
        evt.clientY <= rect.bottom
      ) {
        ripple.x = (evt.clientX - rect.left) * dpr
        ripple.y = (rect.bottom - evt.clientY) * dpr
        ripple.age = 0
        ripple.active = 1
      }
    }

    window.addEventListener('pointermove', onPointerMove, { passive: true })
    window.addEventListener('pointerleave', onPointerLeave, { passive: true })
    window.addEventListener('click', onClick, { passive: true })

    let rafId = 0
    let startTs = performance.now()
    let lastTs = startTs

    const renderFrame = (now: number) => {
      if (!gl) return
      const cfg = propsRef.current
      const dt = Math.min(0.05, Math.max(0.0, (now - lastTs) / 1000))
      lastTs = now
      const elapsed = prefersReduced ? 0 : ((now - startTs) / 1000) * cfg.speed

      const smooth = 1 - Math.exp(-dt * (6 + cfg.bounce * 8))
      pointer.x += (pointer.targetX - pointer.x) * smooth
      pointer.y += (pointer.targetY - pointer.y) * smooth
      pointer.active += (pointer.targetActive - pointer.active) * smooth

      if (ripple.active > 0) {
        ripple.age += dt
        if (ripple.age > 2.4) {
          ripple.active = 0
        }
      }

      const introGain =
        !cfg.intro || prefersReduced ? 1.0 : Math.min(1.0, (now - startTs) / 900)

      const lineRgb = parseHexColor(cfg.lineColor, [0.18, 0.18, 0.18])
      const accentRgb = parseHexColor(cfg.accentColor, [0.89, 0.95, 0.13])

      gl.clearColor(0, 0, 0, 0)
      gl.clear(gl.COLOR_BUFFER_BIT)
      gl.enable(gl.BLEND)
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA)

      gl.useProgram(program)
      gl.bindVertexArray(vao)

      gl.uniform2f(uniforms.resolution, widthPx, heightPx)
      gl.uniform1f(uniforms.time, elapsed)
      gl.uniform3f(uniforms.lineColor, lineRgb[0], lineRgb[1], lineRgb[2])
      gl.uniform3f(uniforms.accentColor, accentRgb[0], accentRgb[1], accentRgb[2])
      gl.uniform1f(uniforms.lightMode, cfg.lightMode ? 1.0 : 0.0)
      gl.uniform1f(uniforms.opacity, cfg.opacity)
      gl.uniform1f(uniforms.lineStyle, cfg.lineStyle === 'dashed' ? 1.0 : 0.0)
      gl.uniform1f(uniforms.spacing, cfg.spacing * dpr)
      gl.uniform1f(uniforms.lineWidth, cfg.lineWidth * dpr)
      gl.uniform1f(uniforms.rotation, (cfg.rotation * Math.PI) / 180)
      gl.uniform1f(uniforms.amplitude, cfg.amplitude * dpr)
      gl.uniform1f(uniforms.scale, cfg.scale)
      gl.uniform1f(uniforms.twist, cfg.twist)
      gl.uniform2f(uniforms.mouse, pointer.x, pointer.y)
      gl.uniform1f(uniforms.mouseActive, cfg.mouseInteraction ? pointer.active : 0.0)
      gl.uniform1f(uniforms.mouseRadius, cfg.mouseRadius * dpr)
      gl.uniform1f(uniforms.mouseStrength, cfg.mouseStrength)
      gl.uniform1f(uniforms.bounce, cfg.bounce)
      gl.uniform4f(uniforms.ripple, ripple.x, ripple.y, ripple.age, ripple.active)
      gl.uniform1f(uniforms.fade, cfg.fade)
      gl.uniform1f(uniforms.intro, introGain)

      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4)
      gl.bindVertexArray(null)
    }

    const tick = (now: number) => {
      if (!isVisible || prefersReduced) {
        rafId = 0
        return
      }
      renderFrame(now)
      rafId = window.requestAnimationFrame(tick)
    }

    const startLoop = () => {
      if (prefersReduced) {
        renderFrame(performance.now())
        return
      }
      if (!rafId && isVisible) {
        lastTs = performance.now()
        rafId = window.requestAnimationFrame(tick)
      }
    }

    const stopLoop = () => {
      if (rafId) {
        window.cancelAnimationFrame(rafId)
        rafId = 0
      }
    }

    const io = new IntersectionObserver(
      (entries) => {
        const entry = entries[0]
        isVisible = entry ? entry.isIntersecting : true
        if (isVisible) startLoop()
        else stopLoop()
      },
      { threshold: 0.01 },
    )
    io.observe(container)

    const onMotionChange = (e: MediaQueryListEvent) => {
      prefersReduced = e.matches
      if (prefersReduced) {
        stopLoop()
        renderFrame(performance.now())
      } else {
        startTs = performance.now()
        startLoop()
      }
    }
    reducedMotionQuery.addEventListener('change', onMotionChange)

    startLoop()

    return () => {
      stopLoop()
      io.disconnect()
      ro.disconnect()
      reducedMotionQuery.removeEventListener('change', onMotionChange)
      window.removeEventListener('pointermove', onPointerMove)
      window.removeEventListener('pointerleave', onPointerLeave)
      window.removeEventListener('click', onClick)
      gl?.deleteBuffer(vbo)
      gl?.deleteVertexArray(vao)
      gl?.deleteProgram(program)
    }
  }, [])

  return (
    <div
      ref={containerRef}
      aria-hidden="true"
      className={`veritas-waves ${className}`.trim()}
      style={{ backgroundColor }}
    >
      <canvas ref={canvasRef} />
    </div>
  )
}
