export type ComponentHealth = {
  name: "database" | "redis" | "worker";
  status: "ok" | "error";
  detail: string | null;
};

export type SystemHealth = {
  status: "ok" | "degraded";
  components: ComponentHealth[];
};
