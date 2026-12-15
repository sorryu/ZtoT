import katex from 'katex'
import 'katex/dist/katex.min.css'
import { useMemo } from 'react'

// LaTeX를 KaTeX로 그린다. 그릴 수 없으면 원문을 보여 준다.
export default function Tex({ latex, block = false }: { latex: string; block?: boolean }) {
  const html = useMemo(
    () => katex.renderToString(latex, { displayMode: block, throwOnError: false }),
    [latex, block],
  )
  return (
    <span className={block ? 'tex tex-block' : 'tex'} dangerouslySetInnerHTML={{ __html: html }} />
  )
}
