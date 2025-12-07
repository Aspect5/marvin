"""Example: Concept extraction for knowledge graphs.

This example demonstrates how to extract granular, technical concepts
from academic or technical text content.
"""

import marvin
from marvin import ConceptExtractionConfig

# Sample text about machine learning
ML_TEXT = """
Gradient descent is an iterative optimization algorithm used to minimize a
loss function. The algorithm works by computing the gradient of the loss
function with respect to the model parameters and updating the parameters
in the direction that reduces the loss.

In stochastic gradient descent (SGD), instead of computing the gradient
over the entire dataset, we compute it over a random subset (mini-batch).
This introduces noise but allows for faster convergence and helps escape
local minima.

The learning rate is a hyperparameter that controls the step size during
optimization. If the learning rate is too high, the algorithm may overshoot
the minimum; if too low, convergence will be slow. Techniques like learning
rate scheduling and adaptive methods (Adam, RMSprop) help address this.

Backpropagation is the algorithm used to compute gradients efficiently in
neural networks. It applies the chain rule of calculus to propagate error
signals backward through the network layers, computing the gradient of the
loss with respect to each weight.
"""


if __name__ == "__main__":
    # Configure extraction for Machine Learning domain
    config = ConceptExtractionConfig(
        domain="Machine Learning",
        min_concepts=5,
        max_concepts=10,
    )

    # Extract concepts from the text
    concepts = marvin.extract_concepts(
        data=ML_TEXT,
        content_name="Neural Network Optimization",
        config=config,
    )

    # Display extracted concepts
    print("\n=== Extracted Concepts ===\n")
    for i, concept in enumerate(concepts, 1):
        print(f"{i}. {concept.name}")
        print(f"   Category: {concept.category}")
        print(f"   Description: {concept.description}\n")


"""
Example output:

=== Extracted Concepts ===

1. Gradient Descent
   Category: Optimization Algorithms
   Description: An iterative optimization algorithm that minimizes a loss function by computing gradients and updating parameters in the direction that reduces loss.

2. Stochastic Gradient Descent
   Category: Optimization Algorithms
   Description: A variant of gradient descent that computes gradients over random mini-batches, enabling faster convergence and escape from local minima.

3. Learning Rate
   Category: Hyperparameters
   Description: A hyperparameter controlling the step size during optimization that determines the magnitude of parameter updates.

4. Learning Rate Scheduling
   Category: Optimization Techniques
   Description: A technique that adjusts the learning rate during training to improve convergence behavior.

5. Backpropagation
   Category: Neural Network Training
   Description: An algorithm that efficiently computes gradients in neural networks by applying the chain rule to propagate error signals backward through layers.

6. Adam Optimizer
   Category: Adaptive Optimization Methods
   Description: An adaptive learning rate optimization algorithm that combines momentum and RMSprop techniques for improved convergence.
"""
