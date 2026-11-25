export interface StoredFile {
  readonly id: string;
  readonly ownerId: string;
  readonly name: string;
  readonly size: number;
  readonly url: string;
}

export function storeFile(ownerId: string, name: string, size: number): StoredFile {
  if (size <= 0) {
    throw new Error('cannot store an empty file');
  }
  if (name.includes('..')) {
    throw new Error('unsafe file name');
  }
  return {
    id: `file_${ownerId}_${name.length}`,
    ownerId,
    name,
    size,
    url: `/files/${ownerId}/${name}`,
  };
}

export function authorizeDownload(file: StoredFile, requesterId: string): boolean {
  return file.ownerId === requesterId;
}
