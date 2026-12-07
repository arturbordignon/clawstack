import type { components } from "./schema";

type Schemas = components["schemas"];

export type User = Schemas["UserOut"];
export type SetupStatus = Schemas["SetupStatus"];
export type Provider = Schemas["ProviderOut"];
export type ProviderKind = Schemas["ProviderKind"];
export type ProviderCreate = Schemas["ProviderCreate"];
export type ModelInfo = Schemas["ModelOut"];
export type Agent = Schemas["AgentOut"];
export type AgentCreate = Schemas["AgentCreate"];
export type AgentUpdate = Schemas["AgentUpdate"];
export type AgentTool = Schemas["AgentTool"];
export type AgentTemplate = Schemas["AgentTemplate"];
export type Tool = Schemas["ToolOut"];
export type Execution = Schemas["ExecutionOut"];
export type ExecutionDetail = Schemas["ExecutionDetail"];
export type ExecutionStatus = Schemas["ExecutionStatus"];
export type TraceEvent = Schemas["EventOut"];
export type Approval = Schemas["ApprovalOut"];
export type Conversation = Schemas["ConversationOut"];
export type Message = Schemas["MessageOut"];
export type Memory = Schemas["MemoryOut"];
export type MemoryKind = Schemas["MemoryKind"];
export type ApiToken = Schemas["ApiTokenOut"];
export type ApiTokenCreated = Schemas["ApiTokenCreated"];
export type UsageReport = Schemas["UsageReport"];
export type UsageBucket = Schemas["UsageBucket"];
