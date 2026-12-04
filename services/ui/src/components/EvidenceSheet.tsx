import * as Dialog from "@radix-ui/react-dialog";
import type { Evidence } from "../api/types";
import { sourceName } from "../lib/format";

type Props = { open: boolean; onClose: () => void; title: string; items: Evidence[]; ids: string[] };

/** Side sheet listing the evidence behind a score: the quote, where it came from, and a link to the source. */
export function EvidenceSheet({ open, onClose, title, items, ids }: Props) {
  const missing = ids.filter((id) => !items.some((e) => e.evidence_id === id));
  return (
    <Dialog.Root open={open} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-paper/70 backdrop-blur-[2px]" />
        <Dialog.Content className="fixed inset-y-0 right-0 z-50 w-full max-w-md animate-slidein overflow-y-auto border-l border-line bg-surface p-6 shadow-[-12px_0_40px_-20px_rgb(var(--ink)/0.35)]">
          <div className="flex items-start justify-between gap-4">
            <div>
              <Dialog.Title className="font-mono text-lg font-semibold">Evidence</Dialog.Title>
              <Dialog.Description className="text-sm text-muted">Behind the {title.toLowerCase()} score</Dialog.Description>
            </div>
            <Dialog.Close className="btn-quiet px-2 py-1" aria-label="Close evidence">Close</Dialog.Close>
          </div>
          <ul className="mt-5 space-y-4">
            {items.map((e) => (
              <li key={e.evidence_id} className="rounded-tight border border-line bg-raised/40 p-4">
                <blockquote className="text-base leading-relaxed">“{e.quote}”</blockquote>
                <p className="mt-1.5 text-sm text-muted">
                  {e.name && <span className="font-medium text-ink">{e.name}</span>} on {sourceName(e.source)}
                </p>
                <p className="mt-1 flex items-center gap-3 text-xs text-muted">
                  <code className="tok-str">{e.evidence_id}</code>
                  <a className="btn-link" href={e.url} target="_blank" rel="noreferrer noopener">Open source</a>
                </p>
              </li>
            ))}
            {missing.map((id) => (
              <li key={id} className="border-l-2 border-line pl-4 text-sm text-muted">{id} — stored with an earlier version</li>
            ))}
          </ul>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
