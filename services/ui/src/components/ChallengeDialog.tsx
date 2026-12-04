import * as Dialog from "@radix-ui/react-dialog";
import { useEffect, useState } from "react";
import { DIMENSION_LABEL, type Dimension } from "../api/types";

type Props = { open: boolean; dimension?: Dimension; claim: string; busy?: boolean; onClose: () => void; onSubmit: (claim: string) => void };

/** U8 — challenge the claim behind a score; the critic re-checks it against its evidence. */
export function ChallengeDialog({ open, dimension, claim, busy, onClose, onSubmit }: Props) {
  const [text, setText] = useState(claim);
  useEffect(() => setText(claim), [claim]);
  return (
    <Dialog.Root open={open} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-paper/70 backdrop-blur-[2px]" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(92vw,32rem)] -translate-x-1/2 -translate-y-1/2 animate-pop panel p-6">
          <Dialog.Title className="font-mono text-lg font-semibold">Challenge this claim</Dialog.Title>
          <Dialog.Description className="mt-1 text-sm text-muted">
            The critic checks the {dimension ? DIMENSION_LABEL[dimension].toLowerCase() : ""} claim against the evidence it cites.
            If the evidence doesn't back it, the claim is removed and the score drops by half a point.
          </Dialog.Description>
          <label className="label mt-4" htmlFor="claim">Claim to check</label>
          <textarea id="claim" className="field min-h-[6rem]" value={text} onChange={(e) => setText(e.target.value)} maxLength={1000} />
          <div className="mt-5 flex justify-end gap-2">
            <Dialog.Close className="btn-quiet">Cancel</Dialog.Close>
            <button className="btn-primary" disabled={busy || text.trim().length < 3} onClick={() => onSubmit(text.trim())}>Send to critic</button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
