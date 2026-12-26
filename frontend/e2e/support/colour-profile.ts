/** A JPG that says its colours are Display P3, as an iPhone's do, and what those are in sRGB. */

type Three = [number, number, number]

/** The primaries of Display P3 and of sRGB, for the white of a profile (D50). */
const P3: Three[] = [
  [0.51512, 0.2412, -0.00105],
  [0.29198, 0.69225, 0.04189],
  [0.1571, 0.06657, 0.78407],
]
/** From XYZ at D50 to linear sRGB, by row. */
const TO_SRGB: Three[] = [
  [3.13386, -1.61687, -0.49062],
  [-0.97877, 1.91614, 0.03345],
  [0.07194, -0.22899, 1.40524],
]
/** A gamma of 2.2, as a profile writes it: 8 bits behind the point. */
const GAMMA = Math.round(2.2 * 256)

/** A profile of version 2: a matrix and one curve. */
function profile(): Buffer {
  const text = 'P3 of a test'
  const desc = Buffer.alloc(12 + text.length + 1 + 78)
  desc.write('desc', 'latin1')
  desc.writeUInt32BE(text.length + 1, 8)
  desc.write(text, 12, 'latin1')
  const right = Buffer.from('text\0\0\0\0None\0', 'latin1')
  const xyz = (values: readonly number[]): Buffer => {
    const tag = Buffer.alloc(20)
    tag.write('XYZ ', 'latin1')
    values.forEach((value, i) => tag.writeInt32BE(Math.round(value * 65536), 8 + i * 4))
    return tag
  }
  const curve = Buffer.alloc(14)
  curve.write('curv', 'latin1')
  curve.writeUInt32BE(1, 8)
  curve.writeUInt16BE(GAMMA, 12)
  const tags: [string, Buffer][] = [
    ['desc', desc],
    ['cprt', right],
    ['wtpt', xyz([0.9642, 1, 0.8249])],
    ['rXYZ', xyz(P3[0]!)],
    ['gXYZ', xyz(P3[1]!)],
    ['bXYZ', xyz(P3[2]!)],
    ['rTRC', curve],
    ['gTRC', curve],
    ['bTRC', curve],
  ]
  const head = Buffer.alloc(128 + 4 + tags.length * 12)
  head.writeUInt32BE(0x02400000, 8)
  head.write('mntrRGB XYZ ', 12, 'latin1')
  head.write('acsp', 36, 'latin1')
  xyz([0.9642, 1, 0.8249]).copy(head, 68, 8)
  head.writeUInt32BE(tags.length, 128)
  const parts = [head]
  let at = head.length
  tags.forEach(([name, tag], i) => {
    const padded = Buffer.concat([tag, Buffer.alloc((4 - (tag.length % 4)) % 4)])
    head.write(name, 132 + i * 12, 'latin1')
    head.writeUInt32BE(at, 136 + i * 12)
    head.writeUInt32BE(tag.length, 140 + i * 12)
    parts.push(padded)
    at += padded.length
  })
  head.writeUInt32BE(at, 0)
  return Buffer.concat(parts)
}

/** The same JPG with the P3 profile in place of any that it has. */
export function taggedP3(jpg: Buffer): Buffer {
  const icc = Buffer.concat([Buffer.from('ICC_PROFILE\0\x01\x01', 'latin1'), profile()])
  const segment = Buffer.alloc(4)
  segment.writeUInt16BE(0xffe2, 0)
  segment.writeUInt16BE(icc.length + 2, 2)
  const parts = [jpg.subarray(0, 2), segment, icc]
  let at = 2
  // The segments with facts come first. The picture starts after the last of them.
  while (jpg[at] === 0xff && jpg[at + 1] !== 0xda) {
    const next = at + 2 + jpg.readUInt16BE(at + 2)
    if (jpg[at + 1] !== 0xe2) parts.push(jpg.subarray(at, next))
    at = next
  }
  return Buffer.concat([...parts, jpg.subarray(at)])
}

/** What a colour of that JPG is in sRGB, in tones of 255. */
export function p3ToSrgb(colour: readonly number[]): number[] {
  const linear = colour.map((tone) => (tone / 255) ** (GAMMA / 256))
  const xyz = [0, 1, 2].map((i) => linear.reduce((sum, value, at) => sum + value * P3[at]![i]!, 0))
  return TO_SRGB.map((row) => {
    const value = Math.min(
      1,
      Math.max(
        0,
        row.reduce((sum, each, i) => sum + each * xyz[i]!, 0),
      ),
    )
    return 255 * (value <= 0.0031308 ? value * 12.92 : 1.055 * value ** (1 / 2.4) - 0.055)
  })
}
