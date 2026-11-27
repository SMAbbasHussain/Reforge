import { sourceFiles } from "./data";

export function downloadText(
  filename: string,
  text: string,
  type = "text/plain",
) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function downloadSource() {
  const { strToU8, zipSync } = await import("fflate");
  const entries = Object.fromEntries(
    Object.entries(sourceFiles).map(([path, text]) => [path, strToU8(text)]),
  );
  entries["README.txt"] = strToU8(
    "Reforge design preview\n\nThese files illustrate source inspection and export. They are not a built or validated application.\n",
  );
  const archive = zipSync(entries);
  const buffer = new ArrayBuffer(archive.byteLength);
  new Uint8Array(buffer).set(archive);
  const url = URL.createObjectURL(
    new Blob([buffer], { type: "application/zip" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = "reforge-source-preview.zip";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
