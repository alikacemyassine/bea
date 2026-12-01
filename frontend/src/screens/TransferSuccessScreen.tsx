/*
 * Screen: TransferSuccessScreen
 * Figma source: Transfer #5 - Successfully.png
 * Generated: 2026-11-27
 */
import Button from "../components/Button";
import { TransferSuccessIllustration } from "../components/Illustrations";
import { formatMoney } from "../data/mockBank";
import { PendingTransfer } from "../types/bank";

export interface TransferSuccessScreenProps {
  draft: PendingTransfer;
  onConfirm: () => void;
}

export function TransferSuccessScreen({ draft, onConfirm }: TransferSuccessScreenProps) {
  return (
    <div className="flex-1 flex flex-col items-center justify-center px-6 py-8 bg-primary text-center gap-6">
      <TransferSuccessIllustration />

      <div className="flex flex-col gap-2 max-w-xs">
        <h2 className="text-heading-2 font-bold text-brand">Transfer successful!</h2>
        <p className="text-body-2 text-primary leading-relaxed">
          You have successfully transferred{" "}
          <span className="font-bold text-coral">{formatMoney(draft.amount)}</span> to{" "}
          <span className="font-bold text-brand">{draft.toName}</span>!
        </p>
      </div>

      <Button onClick={onConfirm} className="w-full mt-2">
        Confirm
      </Button>
    </div>
  );
}

export default TransferSuccessScreen;
