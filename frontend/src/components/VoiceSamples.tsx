// A character's voice samples: what the episode voices are cloned from (Qwen3-TTS). One per tone if needed
// (angry, happy…); the one without emotion is the default. A character with no real recording gets a voice
// invented from its description.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import type { Character } from "../types";

export default function VoiceSamples({ character: c }: { character: Character }) {
  const qc = useQueryClient();
  const done = () => qc.invalidateQueries({ queryKey: ["characters"] });
  const [file, setFile] = useState<File | null>(null);
  const [text, setText] = useState("");
  const [emotions, setEmotions] = useState("");
  const [source, setSource] = useState("");
  const [instruct, setInstruct] = useState(c.voice.notes);
  const [line, setLine] = useState("");
  const add = useMutation({ mutationFn: () => api.addVoiceSample(c.slug, file!, text, emotions, source), onSuccess: done });
  const [say, setSay] = useState("");
  const propose = useMutation({ mutationFn: () => api.proposeVoice(c.slug, file!, text, source, say),
                                onSuccess: (r) => qc.setQueryData(["voice-tries", c.slug], r) });
  const remove = useMutation({ mutationFn: (i: number) => api.removeVoiceSample(c.slug, i), onSuccess: done });
  const design = useMutation({ mutationFn: () => api.designVoice(c.slug, instruct, line),
                               onSuccess: (r) => qc.setQueryData(["voice-tries", c.slug], r) });
  const stemOf = (audio: string) => audio.split("/").pop()!.replace(/\.wav$/, "");
  const adopt = useMutation({ mutationFn: (audio: string) => api.adoptVoice(c.slug, stemOf(audio)),
                              onSuccess: () => { done(); qc.invalidateQueries({ queryKey: ["voice-tries", c.slug] }); } });
  const drop = useMutation({ mutationFn: (audio: string) => api.removeVoiceTry(c.slug, stemOf(audio)),
                             onSuccess: (r) => qc.setQueryData(["voice-tries", c.slug], r) });
  const samples = c.voice.samples ?? [];
  const heard = useMutation({ mutationFn: () => api.voiceHeard(c.slug), onSuccess: done });
  const byDefault = samples.find((s) => !s.emotions.length) ?? samples[0];
  // trying the voice: a sentence said with the clone, the last tries kept to listen again
  const tries = useQuery({ queryKey: ["voice-tries", c.slug], queryFn: () => api.voiceTries(c.slug) });
  const candidates = (tries.data ?? []).filter((t) => t.adopt || t.label);
  const plain = (tries.data ?? []).filter((t) => !t.adopt && !t.label);
  const [tryText, setTryText] = useState("");
  const [tryEmotion, setTryEmotion] = useState("neutral");
  const tryVoice = useMutation({ mutationFn: () => api.tryVoice(c.slug, tryText, tryEmotion),
                                 onSuccess: (r) => qc.setQueryData(["voice-tries", c.slug], r) });

  return (
    <div className="stack">
      <strong>Voix de référence</strong>
      <span className="muted">Les répliques des épisodes sont dites avec la voix clonée de ces extraits (5 à 20 s,
        une seule voix, sans musique, avec leurs mots exacts). Un extrait par ton si besoin ; celui sans émotion sert
        par défaut.</span>
      {samples.length === 0 && <p className="error">Aucune voix : ce personnage ne peut pas parler dans un épisode.</p>}
      {byDefault && byDefault.audio !== c.voice.heard && (
        <div className="notice row">
          <span>Voix pas encore écoutée : une fabrication s'arrête avant les clips tant que tu ne l'as pas gardée (une
            voix refusée après coup oblige à refaire tous ses plans).</span>
          <button disabled={heard.isPending} onClick={() => heard.mutate()}>Voix écoutée, je la garde</button>
        </div>
      )}
      {samples.map((s, i) => (
        <div key={s.audio} className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
          <audio controls src={`/media/${s.audio}`} style={{ height: 32 }} />
          <span>{s.emotions.length ? s.emotions.join(", ") : "par défaut"}</span>
          <span className="muted" style={{ flex: 1, minWidth: 200 }}>« {s.text} »{s.source && ` · ${s.source}`}</span>
          <button className="link" onClick={() => confirm("Supprimer cet extrait ?") && remove.mutate(i)}>supprimer</button>
        </div>
      ))}
      {candidates.length > 0 && (
        <div className="stack">
          <strong>Voix à écouter avant de choisir</strong>
          <span className="muted">Chaque voix dit la même phrase. « Garder cette voix » la met à la place de la voix par
            défaut (les extraits par ton, colère…, restent) ; rien ne change tant que tu ne cliques pas.</span>
          {candidates.map((t) => (
            <div key={t.audio} className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
              <audio controls src={`/media/${t.audio}`} style={{ height: 32 }} />
              <span style={{ flex: 1, minWidth: 220 }}>{t.label ?? "Candidate"} <span className="muted">« {t.text} »</span></span>
              {t.adopt && (t.kept
                ? <span className="badge badge-ok" title="Les répliques de ce personnage sont dites avec cette voix">✓ voix actuelle</span>
                : <button disabled={adopt.isPending}
                    onClick={() => confirm("Garder cette voix pour les répliques de " + c.name + " ?") && adopt.mutate(t.audio)}>
                    {adopt.isPending && adopt.variables === t.audio ? "…" : "Garder cette voix"}</button>)}
              <button className="link" title="Retirer" onClick={() => drop.mutate(t.audio)}>×</button>
            </div>
          ))}
        </div>
      )}
      {samples.length > 0 && (
        <div className="stack">
          <strong>Essayer la voix</strong>
          <span className="muted">Une phrase dite avec la voix clonée, comme dans un épisode (ton choisi : l'extrait de
            ce ton sert de modèle). Environ une minute sur la tour.</span>
          <div className="row" style={{ flexWrap: "wrap" }}>
            <input style={{ flex: 1, minWidth: 240 }} placeholder="Une phrase à faire dire" value={tryText}
                   onChange={(e) => setTryText(e.target.value)} />
            <select value={tryEmotion} onChange={(e) => setTryEmotion(e.target.value)}>
              {["neutral", "happy", "angry", "sad", "surprised", "smug", "excited", "scared", "ironic"].map((e) =>
                <option key={e} value={e}>{e}</option>)}
            </select>
            <button disabled={!tryText.trim() || tryVoice.isPending} onClick={() => tryVoice.mutate()}>
              {tryVoice.isPending ? "La voix parle…" : "Faire dire"}</button>
          </div>
          {plain.map((t) => (
            <div key={t.audio} className="row" style={{ alignItems: "center", flexWrap: "wrap" }}>
              <audio controls src={`/media/${t.audio}`} style={{ height: 32 }} />
              <span>{t.emotion}</span>
              <span className="muted" style={{ flex: 1, minWidth: 200 }}>« {t.text} »</span>
            </div>
          ))}
          {tryVoice.error && <p className="error">{tryVoice.error.message}</p>}
        </div>
      )}
      <details>
        <summary className="muted">Ajouter un extrait (interview, discours…)</summary>
        <div className="stack">
          <input type="file" accept="audio/*,video/*" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <input placeholder="Les mots exacts de l'extrait" value={text} onChange={(e) => setText(e.target.value)} />
          <input placeholder="Émotions servies (angry, happy… ; vide : par défaut)" value={emotions}
                 onChange={(e) => setEmotions(e.target.value)} />
          <input placeholder="Source (vidéo, date)" value={source} onChange={(e) => setSource(e.target.value)} />
          <button disabled={!file || !text.trim() || add.isPending} onClick={() => add.mutate()}>
            {add.isPending ? "Envoi…" : "Ajouter l'extrait"}</button>
          <span className="muted">Ou, sans rien changer : l'extrait devient une voix à écouter, qui dit cette phrase.</span>
          <input placeholder="Phrase à lui faire dire" value={say} onChange={(e) => setSay(e.target.value)} />
          <button disabled={!file || !text.trim() || !say.trim() || propose.isPending} onClick={() => propose.mutate()}>
            {propose.isPending ? "La voix parle… (une à quelques minutes)" : "Proposer à l'écoute"}</button>
        </div>
      </details>
      <details>
        <summary className="muted">Inventer une voix (personnage sans enregistrement réel)</summary>
        <div className="stack">
          <textarea style={{ minHeight: 60 }} placeholder="La voix décrite (en anglais de préférence)" value={instruct}
                    onChange={(e) => setInstruct(e.target.value)} />
          <input placeholder="Une phrase typique du personnage, qu'elle dira" value={line} onChange={(e) => setLine(e.target.value)} />
          <button disabled={!instruct.trim() || !line.trim() || design.isPending} onClick={() => design.mutate()}>
            {design.isPending ? "Invention de la voix… (une à quelques minutes)" : "Proposer une voix à écouter"}</button>
        </div>
      </details>
      {[add, propose, remove, design, adopt, drop].map((m, i) => m.error && <p key={i} className="error">{m.error.message}</p>)}
    </div>
  );
}
