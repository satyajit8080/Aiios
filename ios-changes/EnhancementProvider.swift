import Foundation

/// Selects the ImageEnhancer implementation.
/// Hybrid: Free tier stays on-device (no API cost, private); Pro uses the cloud backend.
enum EnhancementProvider {
    case local
    case cloud(baseURL: URL)

    // Your backend base URL — NOT a secret. Change to your domain.
    static let backendBaseURL = URL(string: "https://api.goacar.in")!

    func makeEnhancer() -> any ImageEnhancer {
        switch self {
        case .local:
            return LocalImageEnhancer()
        case .cloud(let baseURL):
            return CloudImageEnhancer(configuration: .init(baseURL: baseURL))
        }
    }

    static func enhancer(for tier: SubscriptionTier) -> any ImageEnhancer {
        switch tier {
        case .free: return EnhancementProvider.local.makeEnhancer()
        case .pro:  return EnhancementProvider.cloud(baseURL: backendBaseURL).makeEnhancer()
        }
    }

    static let current: EnhancementProvider = .local
}

// ---- Two small edits to route Free/Pro at request time ----
//
// AppContainer.swift — replace the stored `enhancer` with a factory:
//
//     func enhancer(for tier: SubscriptionTier) -> any ImageEnhancer {
//         EnhancementProvider.enhancer(for: tier)
//     }
//
// EnhanceViewModel.swift — drop the stored `enhancer`, keep `container`, and in enhance():
//
//     let enhancer = container.enhancer(for: store.tier)
//     let output = try await enhancer.enhance(SendableImage(image), quality: quality).image
