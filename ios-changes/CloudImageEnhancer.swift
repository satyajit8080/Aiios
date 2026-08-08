import UIKit

/// Talks to the AI Enhance FastAPI backend, which proxies Replicate.
/// NO secrets in the app — only the backend base URL. Async flow:
/// POST /v1/enhance (multipart) -> poll GET /v1/enhance/{id} -> download resultUrl.
struct CloudImageEnhancer: ImageEnhancer {
    struct Configuration: Sendable {
        let baseURL: URL
        var faceEnhance: Bool = true
        var pollInterval: Duration = .seconds(2)
        var timeout: Duration = .seconds(120)
        var maxUploadBytes: Int = 10 * 1024 * 1024
    }

    let configuration: Configuration
    var session: URLSession { .shared }

    private struct EnhanceJob: Decodable {
        let jobId: String
        let status: String        // queued | processing | succeeded | failed
        let resultUrl: String?
        let error: String?
    }

    func enhance(_ image: SendableImage, quality: EnhancementQuality) async throws -> SendableImage {
        try Task.checkCancellation()

        let source = image.image
            .normalizedOrientation()
            .downscaled(maxDimension: quality.maxInputDimension)
        guard let jpeg = source.compressed(maxBytes: configuration.maxUploadBytes) else {
            throw EnhancementError.invalidImage
        }

        let scale = Int(quality.upscaleFactor)          // standard = 2, maximum = 4
        var job = try await submit(jpeg: jpeg, scale: scale)

        let deadline = ContinuousClock.now.advanced(by: configuration.timeout)
        while job.status == "queued" || job.status == "processing" {
            try Task.checkCancellation()
            if ContinuousClock.now >= deadline { throw EnhancementError.processingFailed }
            try await Task.sleep(for: configuration.pollInterval)
            job = try await fetchStatus(jobId: job.jobId)
        }

        guard job.status == "succeeded",
              let resultUrl = job.resultUrl,
              let url = URL(string: resultUrl) else {
            throw EnhancementError.processingFailed
        }

        let (data, response) = try await session.data(from: url)
        guard let http = response as? HTTPURLResponse,
              (200..<300).contains(http.statusCode),
              let result = UIImage(data: data) else {
            throw EnhancementError.renderingFailed
        }
        return SendableImage(result)
    }

    // MARK: - Requests

    private func submit(jpeg: Data, scale: Int) async throws -> EnhanceJob {
        let boundary = "Boundary-\(UUID().uuidString)"
        var request = URLRequest(url: configuration.baseURL.appendingPathComponent("v1/enhance"))
        request.httpMethod = "POST"
        request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        request.httpBody = Self.multipartBody(
            jpeg: jpeg,
            fields: [
                "scale": String(scale),
                "face_enhance": configuration.faceEnhance ? "true" : "false",
                "mode": "standard"
            ],
            boundary: boundary
        )
        return try await send(request)
    }

    private func fetchStatus(jobId: String) async throws -> EnhanceJob {
        let url = configuration.baseURL.appendingPathComponent("v1/enhance/\(jobId)")
        return try await send(URLRequest(url: url))
    }

    private func send(_ request: URLRequest) async throws -> EnhanceJob {
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else {
            throw EnhancementError.processingFailed
        }
        guard (200..<300).contains(http.statusCode) else {
            throw EnhancementError.processingFailed
        }
        do {
            return try JSONDecoder().decode(EnhanceJob.self, from: data)
        } catch {
            throw EnhancementError.processingFailed
        }
    }

    private static func multipartBody(jpeg: Data, fields: [String: String], boundary: String) -> Data {
        var body = Data()
        func append(_ string: String) { body.append(Data(string.utf8)) }
        for (key, value) in fields {
            append("--\(boundary)\r\n")
            append("Content-Disposition: form-data; name=\"\(key)\"\r\n\r\n\(value)\r\n")
        }
        append("--\(boundary)\r\n")
        append("Content-Disposition: form-data; name=\"file\"; filename=\"input.jpg\"\r\n")
        append("Content-Type: image/jpeg\r\n\r\n")
        body.append(jpeg)
        append("\r\n--\(boundary)--\r\n")
        return body
    }
}
