import registry from "../../../backend/app/languages.json";

export const languages = Object.fromEntries(
    Object.entries(registry).map(([id, runtime]) => [id, runtime.label])
);

type Kind = keyof typeof registry.python.types;
export type Signature = {
    io_version?: number;
    function_name?: string;
    return_type?: Kind;
    parameters?: {name: string; type: Kind}[];
};

export function generateBoilerplate(schema: Signature | null | undefined, language: string): string {
    const runtime = registry[language as keyof typeof registry];
    if (!runtime) return "";
    if (!schema?.function_name || !schema.return_type) return runtime.standalone;
    const params = (schema.parameters ?? []).map(({name, type}) =>
        runtime.parameter.replace("$typeName", "{identifier}")
            .replace("$type", runtime.types[type])
            .replace("$ref", type === "string" || type.startsWith("list<") ? "&" : "")
            .replace("{identifier}", name)
    );
    if (language === "python") params.unshift("self");
    return runtime.starter.replace("$name", schema.function_name)
        .replace("$return", runtime.types[schema.return_type])
        .replace("$params", params.join(", ") || (language === "c" ? "void" : ""));
}
