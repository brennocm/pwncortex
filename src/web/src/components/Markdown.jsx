import ReactMarkdown, { defaultUrlTransform } from "react-markdown";
import remarkGfm from "remark-gfm";
import { attachmentUrl } from "../lib/api";

/**
 * Markdown preview. Raw HTML is not rendered; `attachment:<id>` resolves to the
 * project's attachment endpoint, everything else goes through the default
 * URL sanitizer (drops javascript: and friends).
 */
export function Markdown({ children, projectId, className = "" }) {
  const transform = (url) => {
    if (url.startsWith("attachment:")) {
      const id = url.slice(11);
      return projectId && /^[0-9a-f-]{1,64}$/i.test(id) ? attachmentUrl(projectId, id) : "";
    }
    return defaultUrlTransform(url);
  };
  return (
    <div className={`prose-md ${className}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        urlTransform={transform}
        components={{
          a: ({ node: _n, ...p }) => <a {...p} target="_blank" rel="noreferrer noopener" />,
          img: ({ node: _n, ...p }) => <img {...p} loading="lazy" />,
        }}
      >
        {children || ""}
      </ReactMarkdown>
    </div>
  );
}
