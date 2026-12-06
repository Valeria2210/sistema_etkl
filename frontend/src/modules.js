export const modules = [
  ["/clientes", "Clientes (CRM)", ["Admin", "Gerente", "Cajero", "Marketing"]],
  ["/caja", "Caja", ["Admin", "Gerente", "Cajero"]],
  ["/inventario", "Inventario", ["Admin", "Gerente", "Cajero"]],
  ["/panel", "Panel BI", ["Admin", "Gerente", "Marketing"]],
  ["/campanas", "Campañas", ["Admin", "Gerente", "Marketing"]],
  ["/alertas", "Seguridad", ["Admin", "Gerente"]],
  ["/fidelidad", "Mi fidelidad", ["Cliente"]],
  ["/estado", "Estado del sistema", ["Admin", "Gerente", "Marketing", "Cajero"]],
  ["/agente", "Agente universal", ["Admin", "Gerente", "Marketing"]],
];

export const visible = (role) => modules.filter(([, , roles]) => roles.includes(role));
