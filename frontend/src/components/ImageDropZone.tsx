import { useState } from "react";

/** Paste (Ctrl+V), drop, or pick image files. Images copied from a web page ("Copier l'image")
 *  arrive through the clipboard as files. */
export default function ImageDropZone({ onFiles, disabled = false }: {
  onFiles: (files: File[]) => void;
  disabled?: boolean;
}) {
  const [over, setOver] = useState(false);
  const accept = (list: FileList | null) => {
    const files = Array.from(list ?? []).filter((f) => f.type.startsWith("image/"));
    if (files.length && !disabled) onFiles(files);
  };
  return (
    <div className={`dropzone ${over ? "over" : ""}`} tabIndex={0}
         onPaste={(e) => { accept(e.clipboardData.files); }}
         onDragOver={(e) => { e.preventDefault(); setOver(true); }}
         onDragLeave={() => setOver(false)}
         onDrop={(e) => { e.preventDefault(); setOver(false); accept(e.dataTransfer.files); }}>
      <span>Clique ici puis colle (Ctrl+V) une image copiée, glisse des fichiers, ou</span>
      <label className="button">
        choisis des fichiers
        <input type="file" accept="image/png,image/jpeg,image/webp" multiple hidden
               onChange={(e) => { accept(e.target.files); e.target.value = ""; }} />
      </label>
    </div>
  );
}
