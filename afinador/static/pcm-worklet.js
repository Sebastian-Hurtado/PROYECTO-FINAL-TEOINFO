class PCMInput extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Float32Array(1024);
    this.offset = 0;
  }

  process(inputs) {
    const samples = inputs[0]?.[0];
    if (!samples) return true;
    for (let start = 0; start < samples.length;) {
      const count = Math.min(samples.length - start, this.block.length - this.offset);
      this.block.set(samples.subarray(start, start + count), this.offset);
      this.offset += count;
      start += count;
      if (this.offset === this.block.length) {
        this.port.postMessage(this.block.buffer, [this.block.buffer]);
        this.block = new Float32Array(1024);
        this.offset = 0;
      }
    }
    return true;
  }
}

registerProcessor("mic-pcm", PCMInput);
