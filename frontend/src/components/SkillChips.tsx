type Props = {
  title: string
  items?: string[] | null
  empty?: string
}

export function SkillChips({ title, items, empty = '暂无' }: Props) {
  const list = (items || []).filter(Boolean)
  return (
    <div className="struct-block">
      <h4 className="struct-label">{title}</h4>
      {list.length === 0 ? (
        <p className="muted">{empty}</p>
      ) : (
        <div className="skill-chips">
          {list.map((x) => (
            <span key={x}>{x}</span>
          ))}
        </div>
      )}
    </div>
  )
}
