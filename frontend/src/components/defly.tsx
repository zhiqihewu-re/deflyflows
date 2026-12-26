import Image from "next/image";
export function DeflyMark({ size = 30 }: { size?: number }) {
  return (
    <Image unoptimized src="/defly.svg" width={size} height={size} alt="" />
  );
}
export function DeflyBrand() {
  return (
    <span className="inline-flex items-center gap-2.5 font-sans font-semibold tracking-tight whitespace-nowrap">
      <DeflyMark />
      <span>
        Defly <span className="text-primary">Flows</span>
      </span>
    </span>
  );
}
