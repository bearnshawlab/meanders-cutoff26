// Export only combinatorial data from the checksum-pinned external generator.
// Compile with -DMEANDER_SOURCE='"/absolute/path/to/meander_upper.cpp"'.
// Verify that file's SHA-256 before compiling:
// d81895ca308863e7ad4dca4ab24df4f77e2199247592fed6cd06e007824d6d96
// No external cluster solve or floating-point root search is executed.

#ifndef MEANDER_SOURCE
#error "Define MEANDER_SOURCE to the verified external source path."
#endif
#define main archived_meander_main
#include MEANDER_SOURCE
#undef main

#include <atomic>
#include <cmath>
#include <filesystem>
#include <fcntl.h>
#include <limits>
#include <thread>
#include <sys/resource.h>
#include <unistd.h>

static uint64_t peak_resident_bytes() {
    rusage usage{};
    if (getrusage(RUSAGE_SELF, &usage) != 0) std::_Exit(4);
#ifdef __APPLE__
    return usage.ru_maxrss;
#else
    return uint64_t(usage.ru_maxrss) * 1024;
#endif
}

int main(int argc, char **argv) {
    static_assert(sizeof(size_t) >= 8, "large-family export requires 64-bit size_t");
    if (argc < 3 || (argc - 3) % 2) {
        std::cerr << "usage: export_growth_family CUTOFF NEW_OUTPUT_JSON"
                  << " [--abort-mib MIB] [--max-seconds SECONDS]\n";
        return 2;
    }
    int cutoff;
    double abort_mib = 960, max_seconds = 600;
    const std::string partial = std::string(argv[2]) + ".partial";
    try {
        size_t used;
        cutoff = std::stoi(argv[1], &used);
        if (used != std::string(argv[1]).size() || cutoff < 6 || cutoff > 26 || cutoff % 2)
            throw std::runtime_error("export supports even cutoffs from 6 through 26");
        bool seen_memory = false, seen_time = false;
        for (int i = 3; i < argc; i += 2) {
            const std::string option = argv[i];
            const double value = std::stod(argv[i + 1], &used);
            if (used != std::string(argv[i + 1]).size() || !std::isfinite(value) || value <= 0)
                throw std::runtime_error("resource limits must be finite and positive");
            if (option == "--abort-mib" && !seen_memory) {
                abort_mib = value;
                seen_memory = true;
            } else if (option == "--max-seconds" && !seen_time) {
                max_seconds = value;
                seen_time = true;
            } else {
                throw std::runtime_error("unknown or repeated resource option");
            }
        }
        if (abort_mib * 1048576 < 1 || abort_mib >= double(std::numeric_limits<uint64_t>::max()) / 1048576)
            throw std::runtime_error("memory limit is outside the supported byte range");
        if (std::filesystem::symlink_status(argv[2]).type() != std::filesystem::file_type::not_found
                || std::filesystem::symlink_status(partial).type() != std::filesystem::file_type::not_found)
            throw std::runtime_error("refusing to overwrite an existing file or partial output");
    } catch (const std::exception &error) {
        std::cerr << "error: " << error.what() << "\n";
        return 2;
    }
    const uint64_t abort_bytes = uint64_t(abort_mib * 1048576);
    const auto started = std::chrono::steady_clock::now();
    std::atomic<bool> finished{false};
    std::thread monitor([&] {
        while (!finished) {
            const auto elapsed = std::chrono::duration<double>(
                std::chrono::steady_clock::now() - started).count();
            // A monitored early-abort margin, not a kernel hard RSS limit.
            if (peak_resident_bytes() >= abort_bytes || elapsed >= max_seconds) {
                std::cerr << "ABORT: generator resource threshold reached; any .partial output is incomplete\n";
                std::_Exit(3);
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
        }
    });
    int result = 0;
    try {
        const int fd = open(partial.c_str(), O_WRONLY | O_CREAT | O_EXCL, 0600);
        if (fd < 0) throw std::runtime_error("cannot exclusively create partial output");
        close(fd);
        StandardGenerator representatives(cutoff);
        representatives.run();
        std::cerr << "representatives generated: " << representatives.words.size()
                  << "; peak resident bytes: " << peak_resident_bytes() << "\n";
        PrimitiveJumpGenerator primitives(cutoff);
        primitives.run();
        std::cerr << "primitive jumps generated: " << primitives.jumps.size()
                  << "; peak resident bytes: " << peak_resident_bytes() << "\n";
        std::ofstream output(partial);
        if (!output) throw std::runtime_error("cannot create family output");
        output << "{\n  \"cutoff\": " << cutoff << ",\n  \"representatives\": [\n";
        for (size_t i = 0; i < representatives.words.size(); ++i)
            output << "    \"" << representatives.words[i] << "\""
                   << (i + 1 == representatives.words.size() ? "\n" : ",\n");
        output << "  ],\n  \"primitives\": [\n";
        for (size_t i = 0; i < primitives.jumps.size(); ++i) {
            const auto &jump = primitives.jumps[i];
            output << "    [" << jump.displacement << ", \"" << jump.word << "\"]"
                   << (i + 1 == primitives.jumps.size() ? "\n" : ",\n");
        }
        output << "  ]\n}\n";
        output.close();
        if (!output) throw std::runtime_error("family output write failed");
        const auto elapsed = std::chrono::duration<double>(
            std::chrono::steady_clock::now() - started).count();
        if (peak_resident_bytes() >= abort_bytes || elapsed >= max_seconds)
            throw std::runtime_error("resource gate failed before publication; output remains partial");
        finished = true;
        monitor.join();
        // Atomic publication refuses overwrite, even if a destination appeared
        // during generation. Retain the staging link for recovery/provenance.
        std::filesystem::create_hard_link(partial, argv[2]);
        std::cout << std::setprecision(17)
                  << "{\"status\":\"generated\",\"cutoff\":" << cutoff
                  << ",\"representatives\":" << representatives.words.size()
                  << ",\"primitive_jumps\":" << primitives.jumps.size()
                  << ",\"representative_search_nodes\":" << representatives.nodes
                  << ",\"representative_pruned\":" << representatives.pruned
                  << ",\"primitive_search_nodes\":" << primitives.nodes
                  << ",\"primitive_pruned\":" << primitives.pruned
                  << ",\"elapsed_seconds\":" << elapsed
                  << ",\"peak_resident_bytes\":" << peak_resident_bytes() << "}\n";
    } catch (const std::exception &error) {
        std::cerr << "error: " << error.what() << "\n";
        result = 1;
    }
    finished = true;
    if (monitor.joinable()) monitor.join();
    return result;
}
