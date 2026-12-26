/**
 * The three programs that draw an edit, in GLSL. Each is the formula of the server's code, named
 * beside it: change both or neither.
 */
import { BRIGHTNESS, GREYS } from './clipping'

const HEAD = `#version 300 es
precision highp float;
precision highp int;
precision highp sampler2D;
precision highp sampler3D;
precision highp usampler2D;
`

/** One triangle that covers everything. It needs no buffer. */
export const EVERYWHERE = `#version 300 es
void main() {
  gl_Position = vec4(vec2(gl_VertexID & 1, gl_VertexID >> 1) * 4.0 - 1.0, 0.0, 1.0);
}`

const triple = (values: readonly number[]): string => `vec3(${values.join(', ')})`

/**
 * The value of a pixel after the change and the LUT, from 0 to 1: `_changed` of
 * `lut/own_change.py`, then `_interpolate` of `lut/apply.py`.
 */
const afterLut = (raw: boolean): string => `
uniform ${raw ? 'usampler2D' : 'sampler2D'} u_picture;
uniform sampler3D u_lut;
uniform int u_size;     // The LUT's nodes a side, or 0 without one.
uniform bool u_changes;
uniform float u_light;  // 2 to the power of the stops.
uniform float u_contrast;

const vec3 BRIGHTNESS = ${triple(BRIGHTNESS)};

vec3 decoded(vec3 v) {
  return mix(pow((max(v, 0.04045) + 0.055) / 1.055, vec3(2.4)), v / 12.92, lessThanEqual(v, vec3(0.04045)));
}

vec3 encoded(vec3 v) {
  return mix(1.055 * pow(max(v, 0.0031308), vec3(1.0 / 2.4)) - 0.055, v * 12.92, lessThanEqual(v, vec3(0.0031308)));
}

vec3 mixed(vec3 colour) {
  vec3 scaled = colour * float(u_size - 1);
  ivec3 near = min(ivec3(scaled), u_size - 2);
  vec3 part = scaled - vec3(near);
  bool rg = part.r >= part.g, gb = part.g >= part.b, rb = part.r >= part.b;
  // From the near corner to the far one, along the largest part first and the smallest last.
  ivec3 first = rg && rb ? ivec3(1, 0, 0) : !rg && gb ? ivec3(0, 1, 0) : ivec3(0, 0, 1);
  ivec3 last = rb && gb ? ivec3(0, 0, 1) : rg && !gb ? ivec3(0, 1, 0) : ivec3(1, 0, 0);
  float low = min(part.r, part.g), high = max(part.r, part.g);
  float largest = max(high, part.b), smallest = min(low, part.b);
  float middle = max(low, min(high, part.b));
  return (1.0 - largest) * texelFetch(u_lut, near, 0).rgb
    + (largest - middle) * texelFetch(u_lut, near + first, 0).rgb
    + (middle - smallest) * texelFetch(u_lut, near + 1 - last, 0).rgb
    + smallest * texelFetch(u_lut, near + 1, 0).rgb;
}

vec3 afterLut(ivec2 at) {
  vec3 colour = ${raw ? 'vec3(texelFetch(u_picture, at, 0).rgb) / 65535.0' : 'texelFetch(u_picture, at, 0).rgb'};
  if (u_changes) colour = clamp(0.45 + (encoded(decoded(colour) * u_light) - 0.45) * u_contrast, 0.0, 1.0);
  if (u_size > 0) colour = clamp(mixed(colour), 0.0, 1.0);
  return colour;
}
`

/** The picture after the LUT in whole tones, and in the fourth channel its brightness. */
export const measuring = (raw: boolean): string => `${HEAD}${afterLut(raw)}
uniform int u_top;  // The first row of this strip.
out vec4 result;

void main() {
  vec3 colour = afterLut(ivec2(gl_FragCoord.xy) + ivec2(0, u_top));
  result = vec4(colour, dot(colour, BRIGHTNESS));
}`

/** The brightness alone, of four neighbours in a row, so that a quarter as much is read back. */
export const lighting = (raw: boolean): string => `${HEAD}${afterLut(raw)}
out vec4 result;

void main() {
  ivec2 at = ivec2(gl_FragCoord.xy) * ivec2(4, 1);
  // Past the end of a row the last pixel comes again. Nobody counts it.
  int last = textureSize(u_picture, 0).x - 1;
  vec4 lights;
  for (int i = 0; i < 4; i++) {
    lights[i] = dot(afterLut(ivec2(min(at.x + i, last), at.y)), BRIGHTNESS);
  }
  result = lights;
}`

/** The finished tones: `edit/tones.py`. Or, with `u_clipping`, the grey picture of `clipping.ts`. */
export const toning = (raw: boolean): string => `${HEAD}${afterLut(raw)}
uniform sampler2D u_table;  // The look's values at evenly spaced tones, in one row.
uniform vec2 u_stretch;     // The black and the white point: times the first, less the second.
uniform bool u_clipping;
out vec4 result;

float looked(float value) {
  int pieces = textureSize(u_table, 0).x - 1;
  float at = clamp(value * u_stretch.x - u_stretch.y, 0.0, 1.0) * float(pieces);
  int near = min(int(at), pieces - 1);
  return mix(texelFetch(u_table, ivec2(near, 0), 0).r, texelFetch(u_table, ivec2(near + 1, 0), 0).r, at - float(near));
}

float tone(float value) { return floor(value * 255.0 + 0.5); }

void main() {
  vec3 colour = afterLut(ivec2(gl_FragCoord.xy));
  colour = vec3(looked(colour.r), looked(colour.g), looked(colour.b));
  if (u_clipping) {
    float low = tone(looked(0.0)), high = tone(looked(1.0));
    vec3 tones = floor(colour * 255.0 + 0.5);
    float grey = mix(${GREYS.dark}.0, ${GREYS.light}.0, dot(tones, BRIGHTNESS) / 255.0) / 255.0;
    if (all(equal(tones, vec3(low)))) grey = 0.0;
    else if (any(equal(tones, vec3(high)))) grey = 1.0;
    colour = vec3(grey);
  }
  result = vec4(colour, 1.0);
}`

/**
 * The shape, and the size on screen. Each pixel is the mean of as many places of the toned picture
 * as it covers there, 16 each way at most, and outside the photo it is clear.
 */
export const LAYING = `${HEAD}
uniform sampler2D u_toned;
uniform mat3 u_matrix;   // From pixels of the result to pixels of the picture.
uniform float u_height;  // The canvas's, whose rows count from the bottom, or 0.
out vec4 result;

void main() {
  vec2 pixel = gl_FragCoord.xy;
  if (u_height > 0.0) pixel.y = u_height - pixel.y;
  vec3 put = u_matrix * vec3(pixel, 1.0);
  vec2 at = put.xy / put.z;
  vec2 across = dFdx(at), down = dFdy(at);
  vec2 size = vec2(textureSize(u_toned, 0));

  // How many pixels of the result the nearest edge is away. The edge of a turned photo is smooth.
  vec2 step = sqrt(across * across + down * down);
  vec2 inside = min(at, size - at) / step;
  float cover = put.z > 0.0 ? clamp(min(inside.x, inside.y) + 0.5, 0.0, 1.0) : 0.0;
  if (cover == 0.0) {
    result = vec4(0.0);
    return;
  }
  int times = clamp(int(ceil(max(length(across), length(down)) - 0.01)), 1, 16);
  vec3 sum = vec3(0.0);
  for (int y = 0; y < times; y++) {
    for (int x = 0; x < times; x++) {
      vec2 off = (vec2(x, y) + 0.5) / float(times) - 0.5;
      sum += textureLod(u_toned, (at + off.x * across + off.y * down) / size, 0.0).rgb;
    }
  }
  vec3 colour = sum / float(times * times);
  result = vec4(u_height > 0.0 ? colour * cover : colour, cover);
}`
