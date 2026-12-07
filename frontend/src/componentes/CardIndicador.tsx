export function CardIndicador({ titulo, valor, alerta }: { titulo: string; valor: number; alerta?: boolean }) {
  return <div className={alerta ? 'indicador indicador-alerta' : 'indicador'}>
    <dt>{titulo}</dt><dd>{valor.toLocaleString('pt-BR')}</dd>
  </div>
}
