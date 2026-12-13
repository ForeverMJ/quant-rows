// Independent end-to-end oracle using the pinned upstream reader and CPU conversion.
#include "ggml.h"
#include "gguf.h"
#include <stdio.h>
#include <stdlib.h>

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    struct ggml_context *tensors = NULL;
    struct gguf_init_params params = {.no_alloc = false, .ctx = &tensors};
    struct gguf_context *file = gguf_init_from_file(argv[1], params);
    if (!file || !tensors) return 1;
    struct ggml_tensor *t = ggml_get_tensor(tensors, argv[2]);
    if (!t) return 1;
    const struct ggml_type_traits *traits = ggml_get_type_traits(t->type);
    if (!traits || !traits->to_float) return 1;
    const int64_t n = ggml_nelements(t);
    float *out = calloc(n, sizeof(*out));
    if (!out) return 1;
    traits->to_float(t->data, out, n);
    int ok = fwrite(out, sizeof(*out), n, stdout) == (size_t)n;
    free(out);
    gguf_free(file);
    ggml_free(tensors);
    return ok ? 0 : 1;
}
