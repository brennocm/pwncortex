import { buildVector, parseVector } from "../lib/cvss";

describe("cvss vectors", () => {
  it("round-trips a 3.1 vector", () => {
    const v = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H";
    const p = parseVector(v);
    expect(p.version).toBe("3.1");
    expect(buildVector(p.version, p.values)).toBe(v);
  });

  it("keeps 3.0 prefix and extra temporal metrics", () => {
    const p = parseVector("CVSS:3.0/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N/E:F");
    expect(p.version).toBe("3.1");
    expect(buildVector(p.version, p.values, p.extra, p.prefix)).toBe("CVSS:3.0/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N/E:F");
  });

  it("returns null while a base metric is missing", () => {
    expect(buildVector("4.0", { AV: "N" })).toBeNull();
    expect(parseVector("garbage")).toBeNull();
  });
});
