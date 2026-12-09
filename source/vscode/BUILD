package(default_visibility = ["//visibility:public"])

exports_files(
    [
        "c_cpp_properties.json",
        "extensions.json",
        "launch.json",
        "settings.json",
        "tasks.json",
    ],
)

filegroup(
    name = "sources",
    srcs = glob(["*.json", "formatter/*.json", "formatter/*.js"]) + ["BUILD"],
)

exports_files(glob(["formatter/*.json", "formatter/*.js"]))
