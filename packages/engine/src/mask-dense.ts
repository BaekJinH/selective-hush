// The learned matrices use signed int8, with an independent scale per output row.
// Decode once at module load; browser globals are intentionally absent here.
interface PackedLayer { input: number; output: number; weight: string; bias: number[]; scale: number[]; }
export class Dense {
  readonly weights: Float32Array;
  readonly bias: Float32Array;
  readonly inputs: number;
  readonly outputs: number;

  constructor(layer: PackedLayer) {
    this.inputs = layer.input;
    this.outputs = layer.output;
    this.bias = Float32Array.from(layer.bias);
    this.weights = new Float32Array(this.inputs * this.outputs);
    const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
    let index = 0, bits = 0, buffer = 0;
    for (const char of layer.weight) {
      if (char === '=') break;
      const value = alphabet.indexOf(char);
      if (value < 0) throw new Error('Invalid local mask weights');
      bits += 6;
      buffer = (buffer << 6) | value;
      if (bits >= 8) {
        bits -= 8;
        const byte = (buffer >>> bits) & 255;
        this.weights[index] = (byte < 128 ? byte : byte-256) * layer.scale[Math.floor(index/this.inputs)];
        index++;
      }
    }
    if (index !== this.weights.length) throw new Error('Truncated local mask weights');
  }

  logits(input: Float32Array, output: Float32Array): void {
    const weights = this.weights, n = this.inputs;
    let index = 0;
    for (let i = 0; i < this.outputs; i++) {
      // Independent accumulators shorten the dot-product dependency chain on
      // the audio thread. Accumulation remains double precision until output.
      let a = this.bias[i], b = 0, c = 0, d = 0, j = 0;
      for (; j + 3 < n; j += 4) {
        a += weights[index++] * input[j];
        b += weights[index++] * input[j + 1];
        c += weights[index++] * input[j + 2];
        d += weights[index++] * input[j + 3];
      }
      let value = (a + b) + (c + d);
      for (; j < n; j++) value += weights[index++] * input[j];
      output[i] = value;
    }
  }

  evaluate(input: Float32Array, output: Float32Array, sigmoid = false): void {
    this.logits(input, output);
    for (let i = 0; i < this.outputs; i++) {
      const value = output[i];
      output[i] = sigmoid ? 1/(1+Math.exp(-Math.max(-20,Math.min(20,value)))) : Math.max(0,value);
    }
  }
}
