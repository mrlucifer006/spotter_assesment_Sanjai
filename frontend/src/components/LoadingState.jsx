/**
 * Shown while routes are fetched and scored. Skeletons match the sign and
 * card shapes so the layout doesn't jump when results arrive.
 */
export default function LoadingState() {
  return (
    <div className="space-y-2" role="status" aria-live="polite">
      <p className="px-1 text-xs text-ink-soft">
        Finding routes, then checking the forecast at each checkpoint for when you&apos;ll reach it…
      </p>
      <div className="h-[168px] animate-pulse rounded-lg bg-sign/15" />
      {[1, 2].map((item) => (
        <div key={item} className="h-[132px] animate-pulse rounded-lg border border-rule bg-white" />
      ))}
    </div>
  );
}
