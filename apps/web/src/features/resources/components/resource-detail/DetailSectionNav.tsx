import { DETAIL_SECTION_LABELS } from "@/shared/resourceTypes";
import type { ResourceDetailSectionId } from "@/shared/resourceTypes";
import { scrollToSection } from "@/features/resources/lib/detailHelpers";

interface DetailSectionNavProps {
  sections: readonly ResourceDetailSectionId[];
}

export function DetailSectionNav({ sections }: DetailSectionNavProps) {
  return (
    <nav className="detail-nav">
      <p className="mb-2 hidden px-3 text-[10px] font-bold uppercase tracking-wider text-text-tertiary lg:block">
        页面导航
      </p>
      <div className="flex gap-1 overflow-x-auto overscroll-x-contain lg:block lg:space-y-0.5 lg:overflow-visible">
        {sections.map((sectionId) => (
          <button
            key={sectionId}
            type="button"
            className="detail-nav-item"
            onClick={() => scrollToSection(`section-${sectionId}`)}
          >
            {DETAIL_SECTION_LABELS[sectionId]}
          </button>
        ))}
      </div>
    </nav>
  );
}
