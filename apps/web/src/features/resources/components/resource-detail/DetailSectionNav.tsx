import { DETAIL_SECTION_LABELS } from "@/shared/resourceTypes";
import type { ResourceDetailSectionId } from "@/shared/resourceTypes";
import { scrollToSection } from "@/features/resources/lib/detailHelpers";

interface DetailSectionNavProps {
  sections: readonly ResourceDetailSectionId[];
}

export function DetailSectionNav({ sections }: DetailSectionNavProps) {
  return (
    <nav className="detail-nav">
      <p className="mb-2 px-3 text-[10px] font-bold uppercase tracking-wider text-text-tertiary">
        页面导航
      </p>
      <div className="space-y-0.5">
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
