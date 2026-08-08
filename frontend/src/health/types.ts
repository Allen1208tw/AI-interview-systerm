export type ComponentHealth = {
  name: "database" | "redis" | "worker" | "configuration";
  status: "ok" | "error";
  detail: string | null;
};

export type SystemHealth = {
  status: "ok" | "degraded";
  components: ComponentHealth[];
};
