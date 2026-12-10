/** In-place radix-2 transform. Packing L+iR requires one transform per stereo frame. */
export class ComponentFFT {
  readonly real: Float64Array;
  readonly imag: Float64Array;
  private readonly reverse: Uint32Array;
  private readonly cosine: Float64Array;
  private readonly sine: Float64Array;

  constructor(readonly size: number) {
    this.real = new Float64Array(size);
    this.imag = new Float64Array(size);
    this.reverse = new Uint32Array(size);
    this.cosine = new Float64Array(size / 2);
    this.sine = new Float64Array(size / 2);
    for (let i = 1; i < size; i++) {
      this.reverse[i] = (this.reverse[i >> 1] >> 1) | ((i & 1) * (size / 2));
    }
    for (let k = 0; k < size / 2; k++) {
      this.cosine[k] = Math.cos(2 * Math.PI * k / size);
      this.sine[k] = Math.sin(-2 * Math.PI * k / size);
    }
  }

  run(inverse: boolean): void {
    const {size, real, imag} = this;
    for (let i = 0; i < size; i++) {
      const j = this.reverse[i];
      if (j > i) {
        const re = real[i], im = imag[i];
        real[i] = real[j]; imag[i] = imag[j];
        real[j] = re; imag[j] = im;
      }
    }
    for (let width = 2; width <= size; width *= 2) {
      const half = width / 2, stride = size / width;
      for (let start = 0; start < size; start += width) {
        for (let k = 0; k < half; k++) {
          const a = start + k, b = a + half;
          const c = this.cosine[k * stride], s = this.sine[k * stride] * (inverse ? -1 : 1);
          const re = real[b] * c - imag[b] * s;
          const im = real[b] * s + imag[b] * c;
          real[b] = real[a] - re; imag[b] = imag[a] - im;
          real[a] += re; imag[a] += im;
        }
      }
    }
  }
}
