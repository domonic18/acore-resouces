export class BufferReader {
  private view: DataView;
  private _offset = 0;

  constructor(buffer: ArrayBuffer) {
    this.view = new DataView(buffer);
  }

  get length(): number {
    return this.view.byteLength;
  }

  get offset(): number {
    return this._offset;
  }

  seek(offset: number): void {
    this._offset = offset;
  }

  skip(bytes: number): void {
    this._offset += bytes;
  }

  readUint8(): number {
    const value = this.view.getUint8(this._offset);
    this._offset += 1;
    return value;
  }

  readInt16(): number {
    const value = this.view.getInt16(this._offset, true);
    this._offset += 2;
    return value;
  }

  readUint16(): number {
    const value = this.view.getUint16(this._offset, true);
    this._offset += 2;
    return value;
  }

  readInt32(): number {
    const value = this.view.getInt32(this._offset, true);
    this._offset += 4;
    return value;
  }

  readUint32(): number {
    const value = this.view.getUint32(this._offset, true);
    this._offset += 4;
    return value;
  }

  readFloat32(): number {
    const value = this.view.getFloat32(this._offset, true);
    this._offset += 4;
    return value;
  }

  readFloat32Array(count: number): Float32Array {
    const array = new Float32Array(count);
    for (let i = 0; i < count; i++) {
      array[i] = this.readFloat32();
    }
    return array;
  }

  readUint8Array(count: number): Uint8Array {
    const array = new Uint8Array(count);
    for (let i = 0; i < count; i++) {
      array[i] = this.readUint8();
    }
    return array;
  }

  readUint16Array(count: number): Uint16Array {
    const array = new Uint16Array(count);
    for (let i = 0; i < count; i++) {
      array[i] = this.readUint16();
    }
    return array;
  }

  readUint32Array(count: number): Uint32Array {
    const array = new Uint32Array(count);
    for (let i = 0; i < count; i++) {
      array[i] = this.readUint32();
    }
    return array;
  }

  readCString(maxLength: number): string {
    let end = this._offset;
    const limit = Math.min(this._offset + maxLength, this.view.byteLength);
    while (end < limit && this.view.getUint8(end) !== 0) {
      end++;
    }
    const bytes = new Uint8Array(this.view.buffer, this._offset, end - this._offset);
    this._offset = end;
    return new TextDecoder("utf-8").decode(bytes);
  }

  readBytes(count: number): Uint8Array {
    const bytes = new Uint8Array(this.view.buffer, this._offset, count);
    this._offset += count;
    return bytes;
  }
}
