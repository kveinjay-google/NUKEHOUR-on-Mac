/* NUKE HOUR public macOS entry: the in-engine content manager owns imports. */
#include <mach-o/dyld.h>
#include <limits.h>
#include <unistd.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <errno.h>
#include <dlfcn.h>
#include <glob.h>
#include <stdint.h>

static int ensure_directory(char *path)
{
    for (char *p = path + 1; ; p++) {
        if (*p != '/' && *p != '\0') continue;
        char saved = *p;
        *p = '\0';
        if (mkdir(path, 0700) && errno != EEXIST) return -1;
        *p = saved;
        if (!saved) return 0;
    }
}

int main(int argc, char **argv)
{
    char executable[PATH_MAX], resolved[PATH_MAX], runtime[PATH_MAX];
    uint32_t size = sizeof(executable);
    if (_NSGetExecutablePath(executable, &size) || !realpath(executable, resolved))
        return 1;
    char *slash = strrchr(resolved, '/');
    if (!slash) return 1;
    *slash = '\0';
    if (snprintf(runtime, sizeof(runtime), "%s/../Resources/runtime", resolved) >= sizeof(runtime))
        return 1;
    char engine[PATH_MAX], dotnet[PATH_MAX];
    if (snprintf(engine, sizeof(engine), "%s/engine", runtime) >= sizeof(engine) ||
        snprintf(dotnet, sizeof(dotnet), "%s/dotnet/dotnet", runtime) >= sizeof(dotnet))
        return 1;
    if (chdir(engine)) { perror("NUKE HOUR runtime"); return 1; }
    setenv("DOTNET_ROLL_FORWARD", "Major", 1);
    setenv("NUKEHOUR_WINDOW_TITLE", "Nuke Hour", 1);
    char **args = calloc((size_t)argc + 8, sizeof(char *));
    if (!args) return 1;
    args[0] = dotnet;
    args[1] = "bin/OpenRA.dll";
    args[2] = "Game.Mod=ra2";
    args[3] = "Engine.EngineDir=..";
    args[4] = "Engine.ModSearchPaths=../mods,./mods";
    /* Retain the existing external launcher's user-data location. */
    char support[PATH_MAX];
    const char *home = getenv("HOME");
    if (!home || snprintf(support, sizeof(support),
        "Engine.SupportDir=%s/Library/Application Support/Nuke Hour", home) >= sizeof(support))
        return 1;
    if (ensure_directory(support + strlen("Engine.SupportDir="))) { perror("NUKE HOUR data directory"); return 1; }
    args[5] = support;
    for (int i = 1; i < argc; i++) args[i + 5] = argv[i];
    /* Keep the bundle executable as the process identity for macOS privacy prompts. */
    char pattern[PATH_MAX];
    snprintf(pattern, sizeof(pattern), "%s/dotnet/host/fxr/*/libhostfxr.dylib", runtime);
    glob_t matches = {0};
    if (glob(pattern, 0, NULL, &matches) || matches.gl_pathc != 1) return 1;
    void *library = dlopen(matches.gl_pathv[0], RTLD_NOW | RTLD_LOCAL);
    globfree(&matches);
    if (!library) { fprintf(stderr, "%s\n", dlerror()); return 1; }
    struct host_parameters { size_t size; const char *host_path; const char *dotnet_root; };
    typedef int32_t (*init_fn)(int, const char **, const struct host_parameters *, void **);
    typedef int32_t (*run_fn)(void *);
    typedef int32_t (*close_fn)(void *);
    init_fn initialize = (init_fn)dlsym(library, "hostfxr_initialize_for_dotnet_command_line");
    run_fn run = (run_fn)dlsym(library, "hostfxr_run_app");
    close_fn close_host = (close_fn)dlsym(library, "hostfxr_close");
    char dotnet_root[PATH_MAX];
    snprintf(dotnet_root, sizeof(dotnet_root), "%s/dotnet", runtime);
    struct host_parameters parameters = {sizeof(parameters), executable, dotnet_root};
    void *context = NULL;
    if (!initialize || !run || !close_host) return 1;
    int32_t result = initialize(argc + 4, (const char **)(args + 1), &parameters, &context);
    if (result || !context) return 1;
    result = run(context);
    close_host(context);
    free(args);
    return result;
}
