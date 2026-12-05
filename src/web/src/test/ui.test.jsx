import { render, screen } from "@testing-library/react";
import { SeverityChip } from "../components/ui";
import { SeverityBar } from "../components/SeverityBar";
import { importSummary } from "../lib/importSummary";
import { errorMessage } from "../lib/api";

describe("severity display", () => {
  it("labels severity in text, not only color", () => {
    render(<SeverityChip severity="critical" score={9.8} />);
    expect(screen.getByText("Crítica")).toBeInTheDocument();
    expect(screen.getByText("9.8")).toBeInTheDocument();
  });

  it("describes the bar for screen readers", () => {
    render(<SeverityBar counts={{ high: 2, low: 1 }} />);
    expect(screen.getByRole("img")).toHaveAccessibleName("2 alta, 1 baixa");
  });
});

describe("messages", () => {
  it("summarizes import counts", () => {
    expect(importSummary({ assets_created: 2, candidates_created: 1 })).toBe("2 ativos novos, 1 candidato para triagem");
    expect(importSummary({})).toBe("Nada novo neste arquivo.");
  });

  it("extracts FastAPI validation errors", () => {
    const e = { response: { status: 422, data: { detail: [{ loc: ["body", "title"], msg: "too short" }] } } };
    expect(errorMessage(e)).toBe("title: too short");
    expect(errorMessage({ response: { status: 409, data: { detail: "Já importado." } } })).toBe("Já importado.");
  });
});
